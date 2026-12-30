"""HB custom: friend application review, portal users and device slots.

Defaults are constants overridable by environment variables (wiring them into
the settings schema / dashboard would touch the frontend, which is out of
scope for this change):
  HB_PORTAL_DEVICE_LIMIT        default device slots per portal user (3)
  HB_PORTAL_EXPIRE_DAYS         default validity in days (30)
  HB_PORTAL_DATA_LIMIT_GB       default per-person traffic cap in GB, shared
                                across all devices (100; 0 = unlimited)
  HB_PORTAL_GROUP_IDS           comma-separated group ids for new devices
  HB_PORTAL_TEMPLATE_ID         user template whose groups new devices use
  HB_APPLY_RATE_LIMIT_PER_HOUR  public applications per IP per hour (5)

Group selection for a new device user, in order:
  1. HB_PORTAL_GROUP_IDS if set;
  2. the groups of the template named by HB_PORTAL_TEMPLATE_ID;
  3. every non-disabled group (ordered by id) -- friends should see all
     nodes the panel offers; restrict via (1) or (2) if that is too broad.
If no group is available, creation fails with 400 instead of silently
creating a user with no nodes.

Portal token: derived as HMAC-SHA256(jwt secret, "hb-portal:" + query_code)
so the application query page can hand back the portal link after approval
while only the token hash is stored in portal_users. Consequence: the query
code is effectively a portal credential, and the token cannot be rotated
without issuing a new query code.
"""

import asyncio
import hashlib
import ipaddress
import hmac
import os
import re
import secrets
import time
from base64 import urlsafe_b64encode
from collections import defaultdict, deque
from datetime import UTC, datetime as dt, timedelta as td
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.db import AsyncSession
from app.db.crud.admin import build_admin_details
from app.db.models import (
    Admin,
    AdminRole,
    Application,
    ApplicationStatus,
    DeviceSlot,
    DeviceSlotStatus,
    Group,
    PortalUser,
    ProxyHost,
    PortalUserStatus,
    User,
    UserHWID,
    UserStatus,
    UserSubscriptionUpdate,
    UserTemplate,
)
from app.models.admin import AdminDetails
from app.models.user import UserCreate
from app.node.sync import sync_user
from app.operation import BaseOperation, OperatorType
from app.operation.pinyin_data import PINYIN
from app.operation.user import UserOperation
from app.utils.ip_geo import lookup as ip_location
from app.utils.ip_geo import lookup_detail as ip_location_detail
from app.utils.jwt import get_secret_key
from app.utils.logger import get_logger

logger = get_logger("ApplyOperation")

CAPTCHA_TTL_SECONDS = 300
_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


DEFAULT_DEVICE_LIMIT = _env_int("HB_PORTAL_DEVICE_LIMIT", 3)
DEFAULT_EXPIRE_DAYS = _env_int("HB_PORTAL_EXPIRE_DAYS", 30)
# Per-person cap shared by every device slot (enforced in aggregate by
# portal_data_limit_job); 0 = unlimited. GB matches the dashboard form
# conversion (1024**3 bytes, see dashboard/src/utils/formatByte.ts).
DEFAULT_DATA_LIMIT_GB = _env_int("HB_PORTAL_DATA_LIMIT_GB", 100)
GB_BYTES = 1024**3
APPLY_RATE_LIMIT_PER_HOUR = _env_int("HB_APPLY_RATE_LIMIT_PER_HOUR", 5)


def request_origin(request: Request) -> str:
    """Public origin (scheme://host) honoring reverse-proxy headers."""
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    if proto not in ("http", "https"):
        proto = "https"
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc or "")
    host = host.split(",")[0].strip()
    if not host or not _HOST_RE.match(host):
        host = request.url.netloc
    return f"{proto}://{host}"


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


def slugify_name(text: str) -> str:
    """Readable username slug: ASCII kept, Chinese -> pinyin, rest -> '-'."""
    parts: list[str] = []
    for ch in (text or "").strip().lower():
        if ch.isascii() and ch.isalnum():
            parts.append(ch)
        elif ch in PINYIN:
            parts.append(PINYIN[ch])
        elif parts and parts[-1] != "-":
            parts.append("-")
    slug = re.sub(r"-+", "-", "".join(parts)).strip("-")
    return slug[:32].strip("-")


_CLIENT_NAMES = (
    ("v2raya", "v2rayA"),
    ("flclash", "FlClash"),
    ("clash-verge", "Clash Verge"),
    ("clashmeta", "Clash Meta"),
    ("mihomo", "Mihomo"),
    ("v2rayng", "v2rayNG"),
    ("sing-box", "sing-box"),
    ("happ", "Happ"),
    ("streisand", "Streisand"),
    ("shadowrocket", "Shadowrocket"),
    ("nekoray", "NekoRay"),
    ("hiddify", "Hiddify"),
)


def client_name(user_agent: str | None) -> str | None:
    """Short client label from a subscription-fetch user agent."""
    if not user_agent:
        return None
    lowered = user_agent.lower()
    for needle, label in _CLIENT_NAMES:
        if needle in lowered:
            return label
    return user_agent.split("/")[0].split(" ")[0][:32] or None


def _is_self_ip(ip: str | None, self_ips: set[str]) -> bool:
    """Loopback / unspecified / link-local / own node address: the fetch
    came back through the proxy itself, so it says nothing about where
    the user actually is (v2rayA/FlClash updating via the node)."""
    if not ip:
        return True
    if ip in self_ips:
        return True
    try:
        parsed = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return parsed.is_loopback or parsed.is_unspecified or parsed.is_link_local


def _ip_prefix(ip: str) -> str:
    """Coarse network prefix used when GeoCN has no city for an IP."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    bits = 24 if addr.version == 4 else 64
    return str(ipaddress.ip_network(f"{ip}/{bits}", strict=False))


def _aware(value) -> dt | None:
    if value is None:
        return None
    if isinstance(value, dt) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value if isinstance(value, dt) else None


def infer_devices(history_rows, online_real_ips: list[str], self_ips: set[str]) -> list[dict]:
    """Cluster subscription fetches into presumed devices (display only).

    Stock clients (FlClash/v2rayNG/CMFA/Shadowrocket...) never send X-HWID,
    so a real hardware id is unavailable; instead group real-IP fetches by
    client name + city (fallback province, then IP prefix) + ISP. Same key
    is treated as the same presumed device: a home IP change keeps city/ISP,
    while a different city or client shows up as another device. Online IPs
    join a cluster by exact IP or same city+ISP; unmatched online IPs form
    their own '在线连接' entry. Nothing here blocks anything.
    """
    clusters: dict[tuple, dict] = {}
    for row in history_rows:  # newest first
        ip = row.ip
        if not ip or _is_self_ip(ip, self_ips):
            continue
        detail = ip_location_detail(ip)
        if detail and detail.get("internal"):
            continue
        client = client_name(row.user_agent)
        place = None
        isp = None
        if detail:
            place = detail.get("city") or detail.get("province")
            isp = detail.get("isp")
        if not place:
            place = _ip_prefix(ip)
        key = (client or "", place, isp or "")
        seen_at = _aware(row.created_at)
        cluster = clusters.get(key)
        if cluster is None:
            cluster = clusters[key] = {
                "client": client,
                "location": ip_location(ip),
                "isp": isp,
                "_place": place,
                "_ips": [],
                "fetch_count": 0,
                "first_seen": seen_at,
                "last_seen": seen_at,
                "online": False,
            }
        cluster["fetch_count"] += 1
        if ip not in cluster["_ips"]:
            cluster["_ips"].append(ip)
        if seen_at is not None:
            if cluster["first_seen"] is None or seen_at < cluster["first_seen"]:
                cluster["first_seen"] = seen_at
            if cluster["last_seen"] is None or seen_at > cluster["last_seen"]:
                cluster["last_seen"] = seen_at
                cluster["location"] = ip_location(ip) or cluster["location"]

    for ip in online_real_ips:
        detail = ip_location_detail(ip)
        if detail and detail.get("internal"):
            continue
        place = (detail.get("city") or detail.get("province")) if detail else None
        isp = detail.get("isp") if detail else None
        match = None
        for cluster in clusters.values():
            if ip in cluster["_ips"]:
                match = cluster
                break
        if match is None and place:
            for cluster in clusters.values():
                if cluster["_place"] == place and (cluster["isp"] or None) == (isp or None):
                    match = cluster
                    break
        if match is None:
            key = ("", place or _ip_prefix(ip), isp or "", "online")
            match = clusters.get(key)
            if match is None:
                match = clusters[key] = {
                    "client": "在线连接",
                    "location": ip_location(ip),
                    "isp": isp,
                    "_place": place or _ip_prefix(ip),
                    "_ips": [],
                    "fetch_count": 0,
                    "first_seen": None,
                    "last_seen": None,
                    "online": True,
                }
        match["online"] = True
        if ip not in match["_ips"]:
            match["_ips"].insert(0, ip)

    devices = []
    for cluster in clusters.values():
        devices.append(
            {
                "client": cluster["client"],
                "location": cluster["location"],
                "isp": cluster["isp"],
                "ips": cluster["_ips"][:5],
                "ip_count": len(cluster["_ips"]),
                "fetch_count": cluster["fetch_count"],
                "first_seen": _iso(cluster["first_seen"]),
                "last_seen": _iso(cluster["last_seen"]),
                "online": cluster["online"],
            }
        )
    # Online-only entries have no last_seen; treat them as most recent.
    devices.sort(key=lambda d: (d["last_seen"] is None, d["last_seen"] or ""), reverse=True)
    return devices


def _iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, dt) and value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat() if isinstance(value, dt) else str(value)


class ApplyOperation(BaseOperation):
    def __init__(self, operator_type: OperatorType = OperatorType.API):
        super().__init__(operator_type)
        self.user_operator = UserOperation(operator_type=operator_type)
        # In-memory captcha store: id -> (answer, expires_at). Single-use.
        self._captchas: dict[str, tuple[int, float]] = {}
        # In-memory per-IP application timestamps for rate limiting.
        self._apply_hits: dict[str, deque] = defaultdict(deque)

    # ---------- captcha / rate limit ----------
    def new_captcha(self) -> dict:
        now = time.time()
        self._captchas = {k: v for k, v in self._captchas.items() if v[1] > now}
        a, b = secrets.randbelow(9) + 1, secrets.randbelow(9) + 1
        if secrets.randbelow(2):
            question, answer = f"{a} + {b} = ?", a + b
        else:
            hi, lo = max(a, b), min(a, b)
            question, answer = f"{hi} - {lo} = ?", hi - lo
        captcha_id = secrets.token_urlsafe(16)
        self._captchas[captcha_id] = (answer, now + CAPTCHA_TTL_SECONDS)
        return {"captcha_id": captcha_id, "question": question}

    def _check_captcha(self, captcha_id: str, answer) -> bool:
        entry = self._captchas.pop(captcha_id, None)  # single-use: no replay
        if entry is None or entry[1] < time.time():
            return False
        try:
            return int(str(answer).strip()) == entry[0]
        except (TypeError, ValueError):
            return False

    def _check_rate_limit(self, ip: str) -> bool:
        now = time.time()
        hits = self._apply_hits[ip]
        while hits and hits[0] < now - 3600:
            hits.popleft()
        if len(hits) >= APPLY_RATE_LIMIT_PER_HOUR:
            return False
        hits.append(now)
        return True

    # ---------- tokens / urls ----------
    @staticmethod
    async def portal_token_for(query_code: str) -> str:
        secret = await get_secret_key()
        digest = hmac.new(secret.encode(), f"hb-portal:{query_code}".encode(), hashlib.sha256).digest()
        return urlsafe_b64encode(digest).decode().rstrip("=")

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    async def _subscription_url(self, db: AsyncSession, user_id: int, origin: str) -> str | None:
        from app.db.crud.user import get_user_by_id

        loaded = await get_user_by_id(db, user_id, load_admin_role=True)
        if loaded is None:
            return None
        validated = await self.user_operator.validate_user(loaded, include_subscription_url=False)
        raw = await UserOperation.generate_subscription_url(validated)
        path = urlsplit(raw).path or raw
        if not path.startswith("/"):
            path = "/" + path
        return f"{origin}{path}"

    # ---------- helpers ----------
    async def _owner_admin(self, db: AsyncSession) -> AdminDetails | None:
        stmt = (
            select(Admin)
            .join(AdminRole, Admin.role_id == AdminRole.id)
            .where(AdminRole.is_owner.is_(True))
            .options(selectinload(Admin.role))
            .order_by(Admin.id)
            .limit(1)
        )
        db_admin = (await db.execute(stmt)).scalars().first()
        return build_admin_details(db_admin) if db_admin else None

    async def _group_ids(self, db: AsyncSession) -> list[int]:
        env_ids = [p.strip() for p in os.environ.get("HB_PORTAL_GROUP_IDS", "").split(",") if p.strip()]
        if env_ids:
            ids = [int(p) for p in env_ids if p.isdigit()]
            if ids:
                return ids
        template_id = _env_int("HB_PORTAL_TEMPLATE_ID", 0)
        if template_id:
            template = await db.get(UserTemplate, template_id)
            if template is not None and template.group_ids:
                return list(template.group_ids)
        stmt = select(Group.id).where(Group.is_disabled.is_(False)).order_by(Group.id)
        return list((await db.execute(stmt)).scalars().all())

    async def _slots(self, db: AsyncSession, portal_user_id: int) -> list[DeviceSlot]:
        stmt = (
            select(DeviceSlot)
            .where(DeviceSlot.portal_user_id == portal_user_id)
            .options(selectinload(DeviceSlot.user))
            .order_by(DeviceSlot.id)
        )
        return list((await db.execute(stmt)).scalars().all())

    async def _device_dict(self, db: AsyncSession, slot: DeviceSlot, origin: str, *, admin_view: bool) -> dict:
        user = slot.user
        data = {
            "id": slot.id,
            "label": slot.label,
            "status": slot.status.value,
            "username": user.username if user else None,
            "subscription_url": await self._subscription_url(db, slot.user_id, origin) if user else None,
            "used_traffic": int(user.used_traffic or 0) if user else 0,
            "online_at": _iso(user.online_at) if user else None,
            "created_at": _iso(slot.created_at),
        }
        if admin_view:
            history_rows: list[UserSubscriptionUpdate] = []
            self_ips: set[str] = {
                p.strip() for p in os.environ.get("HB_SELF_IPS", "").split(",") if p.strip()
            }
            if user:
                stmt = (
                    select(UserSubscriptionUpdate)
                    .where(UserSubscriptionUpdate.user_id == user.id)
                    .order_by(UserSubscriptionUpdate.created_at.desc(), UserSubscriptionUpdate.id.desc())
                    .limit(200)
                )
                history_rows = list((await db.execute(stmt)).scalars().all())
                # Node host addresses are this server itself; a fetch from
                # one of them looped back through the proxy.
                for addresses in (await db.execute(select(ProxyHost.address))).scalars().all():
                    for address in addresses or []:
                        try:
                            ipaddress.ip_address(address)
                            self_ips.add(address)
                        except ValueError:
                            pass
            last = history_rows[0] if history_rows else None
            last_real = next((r for r in history_rows if not _is_self_ip(r.ip, self_ips)), None)
            sub_history = [
                {
                    "ip": r.ip,
                    "client": client_name(r.user_agent),
                    "user_agent": r.user_agent,
                    "at": _iso(r.created_at),
                    "via_proxy": _is_self_ip(r.ip, self_ips),
                    "location": None if _is_self_ip(r.ip, self_ips) else ip_location(r.ip),
                }
                for r in history_rows[:10]
            ]
            # Sharing detection: one device slot fetched from >=3 distinct
            # real IPs within 24h, or >=2 distinct real IPs online at once.
            # Loopback / own-node fetches never count (proxy loopback).
            cutoff = dt.now(UTC) - td(hours=24)
            recent_real_ips: list[str] = []
            for r in history_rows:
                created = r.created_at
                if created is not None and created.tzinfo is None:
                    created = created.replace(tzinfo=UTC)
                if created is None or created < cutoff or _is_self_ip(r.ip, self_ips):
                    continue
                if r.ip not in recent_real_ips:
                    recent_real_ips.append(r.ip)
            hwids = []
            online_ips: list[str] = []
            if user:
                hwid_rows = (
                    await db.execute(
                        select(UserHWID).where(UserHWID.user_id == user.id).order_by(UserHWID.last_used_at.desc())
                    )
                ).scalars().all()
                hwids = [
                    {
                        "hwid": h.hwid,
                        "device_os": h.device_os,
                        "device_model": h.device_model,
                        "last_used_at": _iso(h.last_used_at),
                    }
                    for h in hwid_rows
                ]
                # Current online IPs from the node bridge (same source as
                # GET /api/node/online_stats/{user_id}/ip); best-effort so a
                # slow node never blocks the device list.
                try:
                    from app.operation.node import NodeOperation

                    result = await asyncio.wait_for(
                        NodeOperation(operator_type=self.operator_type).get_user_ip_list_all_nodes(db, user.id),
                        timeout=5,
                    )
                    seen: set[str] = set()
                    for node_ips in (result.nodes or {}).values():
                        for ip in (node_ips.ips if node_ips else {}):
                            if ip not in seen:
                                seen.add(ip)
                                online_ips.append(ip)
                except Exception as err:
                    logger.warning("Online IP lookup for user %s failed: %s", user.id, err)
            online_real_ips = [ip for ip in online_ips if not _is_self_ip(ip, self_ips)]
            inferred_devices = infer_devices(history_rows, online_real_ips, self_ips)
            sharing_reasons: list[str] = []
            if len(recent_real_ips) >= 3:
                sharing_reasons.append(f"24h内{len(recent_real_ips)}个不同真实IP拉订阅")
            if len(online_real_ips) >= 2:
                sharing_reasons.append(f"当前{len(online_real_ips)}个IP同时在线")
            # Presumed devices active in the last 7 days. One person using
            # phone+computer on one slot also shows 2, so this is a hint for
            # the admin, never a block.
            week_ago = dt.now(UTC) - td(days=7)
            active_inferred = [
                d
                for d in inferred_devices
                if d["online"] or (d["last_seen"] and dt.fromisoformat(d["last_seen"]) >= week_ago)
            ]
            if len(active_inferred) >= 2:
                sharing_reasons.append(f"近7天出现{len(active_inferred)}台推测设备（推测，仅供参考）")
            sharing_ips = list(dict.fromkeys(recent_real_ips + online_real_ips))
            data.update(
                user_id=slot.user_id,
                sharing_suspect=bool(sharing_reasons),
                sharing_ips=sharing_ips if sharing_reasons else [],
                sharing_reason="；".join(sharing_reasons) or None,
                recent_real_ips=recent_real_ips,
                last_sub_ip=last.ip if last else None,
                last_sub_ip_location=ip_location(last.ip) if last and not _is_self_ip(last.ip, self_ips) else None,
                last_sub_user_agent=last.user_agent if last else None,
                last_sub_client=client_name(last.user_agent) if last else None,
                last_sub_at=_iso(last.created_at) if last else None,
                # Most recent fetch that did not loop back through the
                # proxy; this is the IP the admin actually wants to see.
                last_real_sub_ip=last_real.ip if last_real else None,
                last_real_sub_ip_location=ip_location(last_real.ip) if last_real else None,
                last_real_sub_client=client_name(last_real.user_agent) if last_real else None,
                last_real_sub_at=_iso(last_real.created_at) if last_real else None,
                sub_history=sub_history,
                hwids=hwids,
                inferred_devices=inferred_devices,
                online_ips=online_ips,
                online_ip_locations=[
                    {"ip": ip, "location": None if _is_self_ip(ip, self_ips) else ip_location(ip)}
                    for ip in online_ips
                ],
            )
        return data

    async def _prune_orphan_slots(self, db: AsyncSession) -> None:
        """Drop device slots whose sub-user was deleted outside the portal
        (e.g. in the official user list). Orphans otherwise break the
        portal view and collide with reused user ids on new devices."""
        orphans = (
            await db.execute(
                select(DeviceSlot).where(DeviceSlot.user_id.not_in(select(User.id)))
            )
        ).scalars().all()
        for slot in orphans:
            logger.warning("Pruning orphan device slot %s (missing user %s)", slot.id, slot.user_id)
            await db.delete(slot)
        if orphans:
            await db.commit()

    async def _create_device(
        self, db: AsyncSession, portal: PortalUser, label: str, admin: AdminDetails
    ) -> DeviceSlot:
        await self._prune_orphan_slots(db)
        group_ids = await self._group_ids(db)
        if not group_ids:
            raise HTTPException(status_code=400, detail="No available group for new device")
        existing = await self._slots(db, portal.id)
        # Readable username: nickname slug + device sequence (hongbo-1).
        # Same nickname from another person just continues the numbering;
        # the note below always carries the real nickname + device label.
        base = slugify_name(portal.name) or slugify_name((portal.contact or "").split("@")[0]) or f"portal{portal.id}"
        seq = len(existing) + 1
        while True:
            username = f"{base}-{seq}"
            taken = (await db.execute(select(User.id).where(User.username == username))).first()
            if not taken:
                break
            seq += 1
        new_user = UserCreate(
            username=username,
            status=UserStatus.active,
            expire=portal.expire,  # None = never expires
            data_limit=int(portal.data_limit or 0),
            group_ids=group_ids,
            note=f"{portal.name} · {label or f'设备{seq}'}"[:500],
        )
        created = await self.user_operator.create_user(db, new_user, admin, skip_role_limits=True)
        slot = DeviceSlot(
            portal_user_id=portal.id,
            user_id=created.id,
            label=(label or f"设备{seq}")[:64],
            status=DeviceSlotStatus.active,
        )
        db.add(slot)
        await db.commit()
        await db.refresh(slot)
        return slot

    async def _portal_by_token(self, db: AsyncSession, token: str) -> PortalUser:
        stmt = select(PortalUser).where(PortalUser.access_token_hash == self._token_hash(token))
        portal = (await db.execute(stmt)).scalars().first()
        if portal is None:
            raise HTTPException(status_code=404, detail="Not found")
        return portal

    @staticmethod
    def _portal_alert_fields(portal: PortalUser, used_traffic: int) -> dict:
        """Usage/expiry alert fields shared by portal + admin views (hb17).

        usage_percent is None for unlimited users; expire_days_left is None
        for never-expire, negative once expired.
        """
        cap = int(portal.data_limit or 0)
        usage_percent = round(used_traffic * 100 / cap, 1) if cap > 0 else None
        expire_days_left = None
        if portal.expire is not None:
            expire = portal.expire if portal.expire.tzinfo else portal.expire.replace(tzinfo=UTC)
            expire_days_left = (expire - dt.now(UTC)).days
        return {"usage_percent": usage_percent, "expire_days_left": expire_days_left}

    @staticmethod
    def _portal_used_traffic(slots: list[DeviceSlot]) -> int:
        """Aggregate used_traffic across every device of one portal user.

        The cap is per person, shared by all devices; enforcement lives in
        portal_data_limit_job (app/jobs/review_users.py).
        """
        return sum(int(slot.user.used_traffic or 0) for slot in slots if slot.user is not None)

    async def _sync_slot_user(self, db: AsyncSession, slot: DeviceSlot, portal: PortalUser) -> None:
        """Push portal expire/status onto the slot's sub-user and sync nodes."""
        user = slot.user or await db.get(User, slot.user_id)
        if user is None:
            return
        user.expire = portal.expire
        user.data_limit = int(portal.data_limit or 0)
        if portal.status == PortalUserStatus.disabled or slot.status == DeviceSlotStatus.disabled:
            user.status = UserStatus.disabled
        elif user.status == UserStatus.disabled:
            user.status = UserStatus.active
        user.last_status_change = dt.now(UTC)
        await db.commit()
        await sync_user(user)

    # ---------- public: apply ----------
    async def submit_application(self, db: AsyncSession, payload, request: Request) -> dict:
        ip = client_ip(request)
        if not self._check_rate_limit(ip):
            raise HTTPException(status_code=429, detail="Too many applications, try again later")
        if not self._check_captcha(payload.captcha_id, payload.captcha_answer):
            raise HTTPException(status_code=400, detail="Captcha incorrect or expired")
        query_code = secrets.token_urlsafe(24)  # 32 chars
        app_row = Application(
            name=payload.name.strip()[:128],
            contact=(payload.contact or "").strip()[:256],
            note=(payload.note or "").strip()[:1000],
            query_code=query_code,
            status=ApplicationStatus.pending,
            apply_ip=ip,
        )
        db.add(app_row)
        await db.commit()
        await db.refresh(app_row)
        asyncio.create_task(self._notify_new_application(app_row.name, app_row.contact, app_row.note))
        return {"query_code": query_code}

    async def _notify_new_application(self, name: str, contact: str, note: str) -> None:
        """Reuse the existing Telegram notification channel (user entity)."""
        try:
            from app.notification.client import send_telegram_message
            from app.notification.helpers import get_telegram_channel
            from app.settings import notification_settings
            from app.utils.helpers import escape_tg_html

            settings = await notification_settings()
            if not settings.notify_telegram:
                return
            chat_id, topic_id = get_telegram_channel(settings, "user")
            n, c, t = escape_tg_html((name, contact or "-", note or "-"))
            text = (
                "🆕 #New_Application\n➖➖➖➖➖➖➖➖➖\n"
                f"<b>Name:</b> <code>{n}</code>\n<b>Contact:</b> <code>{c}</code>\n"
                f"<b>Note:</b> <code>{t}</code>\n<i>Review it in the dashboard.</i>"
            )
            await send_telegram_message(text, chat_id, topic_id)
        except Exception as err:  # notification must never break applying
            logger.warning("New-application notification failed: %s", err)

    async def query_application(self, db: AsyncSession, query_code: str, origin: str) -> dict:
        stmt = select(Application).where(Application.query_code == query_code)
        app_row = (await db.execute(stmt)).scalars().first()
        if app_row is None:
            raise HTTPException(status_code=404, detail="Not found")
        result = {
            "status": app_row.status.value,
            "name": app_row.name,
            "portal_url": None,
            "subscription_url": None,
        }
        if app_row.status == ApplicationStatus.approved and app_row.portal_user_id:
            token = await self.portal_token_for(query_code)
            result["portal_url"] = f"{origin}/portal/{token}"
            slots = await self._slots(db, app_row.portal_user_id)
            if slots:
                result["subscription_url"] = await self._subscription_url(db, slots[0].user_id, origin)
        return result

    # ---------- public: portal ----------
    async def portal_view(self, db: AsyncSession, token: str, origin: str) -> dict:
        await self._prune_orphan_slots(db)
        portal = await self._portal_by_token(db, token)
        slots = await self._slots(db, portal.id)
        return {
            "name": portal.name,
            "device_limit": portal.device_limit,
            "expire": _iso(portal.expire),
            "data_limit": int(portal.data_limit or 0),
            "used_traffic": self._portal_used_traffic(slots),
            **self._portal_alert_fields(portal, self._portal_used_traffic(slots)),
            "status": portal.status.value,
            "devices": [await self._device_dict(db, s, origin, admin_view=False) for s in slots],
        }

    async def portal_add_device(self, db: AsyncSession, token: str, label: str, origin: str) -> dict:
        portal = await self._portal_by_token(db, token)
        if portal.status == PortalUserStatus.disabled:
            raise HTTPException(status_code=403, detail="Portal user is disabled")
        slots = await self._slots(db, portal.id)
        if portal.device_limit and len(slots) >= portal.device_limit:  # 0 = unlimited
            raise HTTPException(status_code=400, detail="Device limit reached")
        admin = await self._owner_admin(db)
        if admin is None:
            raise HTTPException(status_code=500, detail="No owner admin configured")
        slot = await self._create_device(db, portal, label, admin)
        slot = (await self._slots(db, portal.id))[-1] if slot.id is None else slot
        # Reload with user relationship for the response.
        stmt = select(DeviceSlot).where(DeviceSlot.id == slot.id).options(selectinload(DeviceSlot.user))
        slot = (await db.execute(stmt)).scalars().first()
        return await self._device_dict(db, slot, origin, admin_view=False)

    async def portal_delete_device(self, db: AsyncSession, token: str, slot_id: int) -> dict:
        portal = await self._portal_by_token(db, token)
        slot = await self._get_slot(db, portal.id, slot_id)
        await self._remove_slot(db, slot)
        return {"ok": True}

    async def _get_slot(self, db: AsyncSession, portal_user_id: int, slot_id: int) -> DeviceSlot:
        stmt = (
            select(DeviceSlot)
            .where(DeviceSlot.id == slot_id, DeviceSlot.portal_user_id == portal_user_id)
            .options(selectinload(DeviceSlot.user))
        )
        slot = (await db.execute(stmt)).scalars().first()
        if slot is None:
            raise HTTPException(status_code=404, detail="Device not found")
        return slot

    async def _remove_slot(self, db: AsyncSession, slot: DeviceSlot) -> None:
        """Delete (not just disable) the sub-user so its credential dies with
        the slot; traffic history for that device is discarded with it."""
        user_id = slot.user_id
        admin = await self._owner_admin(db)
        await db.delete(slot)
        await db.commit()
        if admin is not None:
            try:
                await self.user_operator.remove_user_by_id(db, user_id, admin)
                return
            except Exception as err:
                logger.warning("Removing device user %s failed, disabling instead: %s", user_id, err)
        user = await db.get(User, user_id)
        if user is not None:
            user.status = UserStatus.disabled
            await db.commit()
            await sync_user(user)

    # ---------- admin ----------
    async def list_applications(self, db: AsyncSession, status: str | None) -> dict:
        stmt = select(Application).order_by(Application.created_at.desc(), Application.id.desc())
        count_stmt = select(func.count(Application.id))
        if status:
            try:
                wanted = ApplicationStatus(status)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid status")
            stmt = stmt.where(Application.status == wanted)
            count_stmt = count_stmt.where(Application.status == wanted)
        rows = list((await db.execute(stmt.limit(200))).scalars().all())
        total = int((await db.execute(count_stmt)).scalar() or 0)
        pending = int(
            (
                await db.execute(
                    select(func.count(Application.id)).where(Application.status == ApplicationStatus.pending)
                )
            ).scalar()
            or 0
        )
        items = [
            {
                "id": r.id,
                "name": r.name,
                "contact": r.contact,
                "note": r.note,
                "query_code": r.query_code,
                "status": r.status.value,
                "apply_ip": r.apply_ip,
                "apply_ip_location": ip_location(r.apply_ip),
                "created_at": _iso(r.created_at),
                "reviewed_at": _iso(r.reviewed_at),
                "reviewer_admin_id": r.reviewer_admin_id,
                "portal_user_id": r.portal_user_id,
            }
            for r in rows
        ]
        return {"items": items, "total": total, "pending_total": pending}

    async def approve_application(
        self, db: AsyncSession, application_id: int, payload, admin: AdminDetails, origin: str
    ) -> dict:
        app_row = await db.get(Application, application_id)
        if app_row is None:
            raise HTTPException(status_code=404, detail="Application not found")
        if app_row.status != ApplicationStatus.pending:
            raise HTTPException(status_code=400, detail="Application already reviewed")
        # 0 is meaningful (unlimited / never expires); only None means default.
        device_limit = payload.device_limit if payload and payload.device_limit is not None else DEFAULT_DEVICE_LIMIT
        expire_days = payload.expire_days if payload and payload.expire_days is not None else DEFAULT_EXPIRE_DAYS
        # None = default cap, 0 = unlimited, >0 = explicit GB for this person.
        data_limit_gb = (
            payload.data_limit_gb if payload and payload.data_limit_gb is not None else DEFAULT_DATA_LIMIT_GB
        )
        data_limit = int(round(float(data_limit_gb) * GB_BYTES)) if float(data_limit_gb) > 0 else 0
        expire_at = dt.now(UTC) + td(days=int(expire_days)) if int(expire_days) > 0 else None
        if not await self._group_ids(db):
            raise HTTPException(status_code=400, detail="No available group for new device")
        token = await self.portal_token_for(app_row.query_code)
        # Reuse the portal row if a previous approve attempt created it but
        # failed before marking the application approved (same token hash).
        existing = (
            await db.execute(
                select(PortalUser).where(PortalUser.access_token_hash == self._token_hash(token))
            )
        ).scalars().first()
        if existing is not None:
            portal = existing
            portal.device_limit = int(device_limit)
            portal.expire = expire_at
            # A reused portal row may carry a manually-set cap; only an
            # explicit data_limit_gb in the payload overrides it.
            if payload and payload.data_limit_gb is not None:
                portal.data_limit = data_limit
            portal.status = PortalUserStatus.active
            await db.commit()
            await db.refresh(portal)
            owner = await self._owner_admin(db) or admin
            slots = await self._slots(db, portal.id)
            for existing_slot in slots:
                await self._sync_slot_user(db, existing_slot, portal)
            slot = slots[0] if slots else await self._create_device(db, portal, "设备1", owner)
            app_row.status = ApplicationStatus.approved
            app_row.reviewed_at = dt.now(UTC)
            app_row.reviewer_admin_id = admin.id
            app_row.portal_user_id = portal.id
            await db.commit()
            return {
                "portal_url": f"{origin}/portal/{token}",
                "subscription_url": await self._subscription_url(db, slot.user_id, origin),
                "query_code": app_row.query_code,
                "portal_user_id": portal.id,
            }
        portal = PortalUser(
            name=app_row.name,
            contact=app_row.contact,
            access_token_hash=self._token_hash(token),
            device_limit=int(device_limit),
            expire=expire_at,
            data_limit=data_limit,
            status=PortalUserStatus.active,
        )
        db.add(portal)
        await db.commit()
        await db.refresh(portal)
        owner = await self._owner_admin(db) or admin
        slot = await self._create_device(db, portal, "设备1", owner)
        app_row.status = ApplicationStatus.approved
        app_row.reviewed_at = dt.now(UTC)
        app_row.reviewer_admin_id = admin.id
        app_row.portal_user_id = portal.id
        await db.commit()
        return {
            "portal_url": f"{origin}/portal/{token}",
            "subscription_url": await self._subscription_url(db, slot.user_id, origin),
            "query_code": app_row.query_code,
            "portal_user_id": portal.id,
        }

    async def reject_application(self, db: AsyncSession, application_id: int, admin: AdminDetails) -> dict:
        app_row = await db.get(Application, application_id)
        if app_row is None:
            raise HTTPException(status_code=404, detail="Application not found")
        if app_row.status != ApplicationStatus.pending:
            raise HTTPException(status_code=400, detail="Application already reviewed")
        app_row.status = ApplicationStatus.rejected
        app_row.reviewed_at = dt.now(UTC)
        app_row.reviewer_admin_id = admin.id
        await db.commit()
        return {"ok": True, "status": app_row.status.value}

    async def list_portal_users(self, db: AsyncSession, origin: str) -> dict:
        stmt = select(PortalUser).order_by(PortalUser.id)
        portals = list((await db.execute(stmt)).scalars().all())
        items = []
        for portal in portals:
            slots = await self._slots(db, portal.id)
            items.append(
                {
                    "id": portal.id,
                    "name": portal.name,
                    "contact": portal.contact,
                    "device_limit": portal.device_limit,
                    "expire": _iso(portal.expire),
                    "data_limit": int(portal.data_limit or 0),
                    "used_traffic": self._portal_used_traffic(slots),
                    **self._portal_alert_fields(portal, self._portal_used_traffic(slots)),
                    "status": portal.status.value,
                    "created_at": _iso(portal.created_at),
                    "devices": [await self._device_dict(db, s, origin, admin_view=True) for s in slots],
                }
            )
        return {"items": items, "total": len(items)}

    async def update_portal_user(self, db: AsyncSession, portal_user_id: int, payload, origin: str) -> dict:
        portal = await db.get(PortalUser, portal_user_id)
        if portal is None:
            raise HTTPException(status_code=404, detail="Portal user not found")
        fields = payload.model_fields_set if payload else set()
        if "device_limit" in fields and payload.device_limit is not None:
            # Lowering the limit never deletes existing devices; it only
            # blocks adding new ones until slots drop below the limit.
            portal.device_limit = max(0, int(payload.device_limit))
        if "expire" in fields:
            portal.expire = payload.expire
        if "data_limit" in fields and payload.data_limit is not None:
            portal.data_limit = max(0, int(payload.data_limit))
        if "status" in fields and payload.status:
            try:
                portal.status = PortalUserStatus(payload.status)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid status")
        await db.commit()
        for slot in await self._slots(db, portal.id):
            await self._sync_slot_user(db, slot, portal)
        # Manual top-up: if the (possibly raised) per-person cap now covers
        # aggregate usage, restore limited devices immediately instead of
        # waiting for portal_data_limit_job's next cycle. Expired/disabled
        # users are left alone.
        slots = await self._slots(db, portal.id)
        cap = int(portal.data_limit or 0)
        if portal.status == PortalUserStatus.active and (cap == 0 or self._portal_used_traffic(slots) < cap):
            for slot in slots:
                user = slot.user
                if (
                    user is not None
                    and slot.status == DeviceSlotStatus.active
                    and user.status == UserStatus.limited
                    and not user.is_expired
                ):
                    user.status = UserStatus.active
                    user.last_status_change = dt.now(UTC)
                    await db.commit()
                    await sync_user(user)
        slots = await self._slots(db, portal.id)
        return {
            "id": portal.id,
            "name": portal.name,
            "contact": portal.contact,
            "device_limit": portal.device_limit,
            "expire": _iso(portal.expire),
            "data_limit": int(portal.data_limit or 0),
            "used_traffic": self._portal_used_traffic(slots),
            **self._portal_alert_fields(portal, self._portal_used_traffic(slots)),
            "status": portal.status.value,
            "created_at": _iso(portal.created_at),
            "devices": [await self._device_dict(db, s, origin, admin_view=True) for s in slots],
        }

    async def set_slot_disabled(
        self, db: AsyncSession, portal_user_id: int, slot_id: int, disabled: bool, origin: str
    ) -> dict:
        portal = await db.get(PortalUser, portal_user_id)
        if portal is None:
            raise HTTPException(status_code=404, detail="Portal user not found")
        slot = await self._get_slot(db, portal_user_id, slot_id)
        slot.status = DeviceSlotStatus.disabled if disabled else DeviceSlotStatus.active
        slot.disabled_at = dt.now(UTC) if disabled else None
        await db.commit()
        await self._sync_slot_user(db, slot, portal)
        stmt = select(DeviceSlot).where(DeviceSlot.id == slot.id).options(selectinload(DeviceSlot.user))
        slot = (await db.execute(stmt)).scalars().first()
        return await self._device_dict(db, slot, origin, admin_view=True)

    async def delete_device(self, db: AsyncSession, portal_user_id: int, slot_id: int) -> dict:
        """Admin: delete one device slot and its sub-user (credential dies)."""
        portal = await db.get(PortalUser, portal_user_id)
        if portal is None:
            raise HTTPException(status_code=404, detail="Portal user not found")
        slot = await self._get_slot(db, portal_user_id, slot_id)
        await self._remove_slot(db, slot)
        return {"ok": True}

    async def delete_portal_user(self, db: AsyncSession, portal_user_id: int) -> dict:
        """Admin: delete the portal user and every device sub-user.

        Irreversible. The application row is kept for history with its
        portal_user_id nulled by the FK ON DELETE SET NULL.
        """
        portal = await db.get(PortalUser, portal_user_id)
        if portal is None:
            raise HTTPException(status_code=404, detail="Portal user not found")
        for slot in await self._slots(db, portal.id):
            await self._remove_slot(db, slot)
        await db.delete(portal)
        await db.commit()
        return {"ok": True}
