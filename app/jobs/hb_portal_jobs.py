"""HB custom jobs (hb17): GeoCN auto-update + portal traffic/expiry reminders.

Both are notify-only: nothing here blocks or limits anyone (enforcement of
the per-person cap stays in portal_data_limit_job).
"""

import json
import os
from datetime import UTC, datetime as dt, timedelta as td

from sqlalchemy import select

from app import notification, scheduler
from app.db import GetDB
from app.db.models import DeviceSlot, PortalUser, PortalUserStatus, User
from app.utils import geocn_update, ip_geo
from app.utils.logger import get_logger
from config import runtime_settings

logger = get_logger("hb-portal-jobs")

_GB = 1024**3


def _reminder_state_file():
    return ip_geo.persist_dir() / "portal_reminders.json"


def _read_reminder_state() -> dict:
    try:
        return json.loads(_reminder_state_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_reminder_state(state: dict) -> None:
    try:
        path = _reminder_state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as err:
        logger.warning("Portal reminder state write failed: %s", err)


def _thresholds(portal: PortalUser, used: int, now: dt) -> list[tuple[str, str]]:
    """(kind, message) pairs currently crossed by one portal user."""
    out: list[tuple[str, str]] = []
    cap = int(portal.data_limit or 0)
    if cap > 0:
        percent = used * 100 / cap
        if percent >= 100:
            out.append(
                ("usage_100", f"{portal.name} 流量已用完（{used / _GB:.1f}G / {cap / _GB:.0f}G）")
            )
        elif percent >= 80:
            out.append(
                ("usage_80", f"{portal.name} 流量已用 {percent:.0f}%（{used / _GB:.1f}G / {cap / _GB:.0f}G）")
            )
    if portal.expire is not None:
        expire = portal.expire if portal.expire.tzinfo else portal.expire.replace(tzinfo=UTC)
        days_left = (expire - now).days
        if expire <= now:
            out.append(("expired", f"{portal.name} 账号已到期（{expire:%Y-%m-%d}）"))
        elif days_left <= 3:
            out.append(("expire_3d", f"{portal.name} 账号 {days_left} 天后到期（{expire:%Y-%m-%d}）"))
    return out


async def portal_reminder_job(force: bool = False):
    """Daily: notify the admin once per portal user per crossed threshold.

    State lives in <HB_PERSIST_DIR>/portal_reminders.json. A threshold that
    stops being crossed (top-up, renewal, usage reset) is forgotten, so
    crossing it again notifies again. When no notification channel is
    configured the reminder is only logged and NOT marked sent.
    """
    state = _read_reminder_state()
    now = dt.now(UTC)
    if not force and state.get("last_run"):
        try:
            if (now - dt.fromisoformat(state["last_run"])).total_seconds() < 20 * 3600:
                return
        except ValueError:
            pass
    state["last_run"] = now.isoformat()
    sent_state: dict = state.get("sent") or {}

    async with GetDB() as db:
        portals = list(
            (await db.execute(select(PortalUser).where(PortalUser.status == PortalUserStatus.active)))
            .scalars()
            .all()
        )
        used_by_portal: dict[int, int] = {}
        rows = (
            await db.execute(
                select(DeviceSlot.portal_user_id, User.used_traffic).join(User, User.id == DeviceSlot.user_id)
            )
        ).all()
        for portal_id, used in rows:
            used_by_portal[portal_id] = used_by_portal.get(portal_id, 0) + int(used or 0)

    for portal in portals:
        key = str(portal.id)
        crossed = _thresholds(portal, used_by_portal.get(portal.id, 0), now)
        crossed_kinds = {kind for kind, _ in crossed}
        already = set(sent_state.get(key) or [])
        for kind, message in crossed:
            if kind in already:
                continue
            try:
                delivered = await notification.portal_reminder(portal.id, portal.name, kind, message)
            except Exception as err:
                logger.warning("Portal reminder failed for %s: %s", portal.name, err)
                delivered = False
            if delivered:
                already.add(kind)
                logger.info("Portal reminder sent: %s", message)
            else:
                logger.info("Portal reminder (no channel configured): %s", message)
        # Forget thresholds no longer crossed so they can fire again later.
        already &= crossed_kinds
        if already:
            sent_state[key] = sorted(already)
        else:
            sent_state.pop(key, None)
    state["sent"] = sent_state
    _write_reminder_state(state)


async def geocn_auto_update_job():
    await geocn_update.maybe_auto_update()


if runtime_settings.role.runs_scheduler:
    now = dt.now(UTC)
    scheduler.add_job(
        geocn_auto_update_job,
        "interval",
        hours=6,
        coalesce=True,
        max_instances=1,
        start_date=now + td(minutes=5),
        id="geocn_auto_update",
        replace_existing=True,
    )
    scheduler.add_job(
        portal_reminder_job,
        "interval",
        hours=1,
        coalesce=True,
        max_instances=1,
        start_date=now + td(minutes=10),
        id="portal_reminder",
        replace_existing=True,
    )
