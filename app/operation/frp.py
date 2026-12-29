"""HB custom: frps tunnel management.

Talks to two loopback services on the frps host:
  * frps webServer dashboard API (read-only: server info / proxies / clients,
    plus clearing offline proxies) -- basic auth from env.
  * the HB frp host helper (deploy/frp-helper) for the actions frps cannot
    do itself: editing allowPorts + restarting frps, opening firewall
    ports, and dropping live connections.

Environment:
  HB_FRP_API_URL       frps dashboard API base (default http://127.0.0.1:17500)
  HB_FRP_USERNAME      frps webServer user
  HB_FRP_PASSWORD      frps webServer password
  HB_FRP_HELPER_URL    helper base (default http://127.0.0.1:17501)
  HB_FRP_HELPER_TOKEN  helper bearer token
  HB_FRP_SERVER_ADDR   public frps address shown in frpc snippets
  HB_FRP_SERVER_PORT   frps bind port shown in frpc snippets (default 37000)

A mapping cannot be created from the server alone: frpc on the client side
must declare the proxy. Creating a mapping here records it in the ledger,
opens the firewall port, and returns the frpc.toml snippet to paste on the
client. The overview cross-checks ledger rows against live frps proxies.
"""

import asyncio
import base64
import json
import os
import re
import urllib.error
import urllib.request
from fastapi import HTTPException
from sqlalchemy import select

from app.db import AsyncSession
from app.db.models import FrpMapping

API_URL = os.environ.get("HB_FRP_API_URL", "http://127.0.0.1:17500").rstrip("/")
API_USER = os.environ.get("HB_FRP_USERNAME", "")
API_PASS = os.environ.get("HB_FRP_PASSWORD", "")
HELPER_URL = os.environ.get("HB_FRP_HELPER_URL", "http://127.0.0.1:17501").rstrip("/")
HELPER_TOKEN = os.environ.get("HB_FRP_HELPER_TOKEN", "")
SERVER_ADDR = os.environ.get("HB_FRP_SERVER_ADDR", "your-server.example.com")
SERVER_PORT = int(os.environ.get("HB_FRP_SERVER_PORT", "37000") or 37000)

PROXY_TYPES = ("tcp", "udp")


def _configured() -> bool:
    return bool(API_USER and API_PASS)


def _request_sync(method: str, url: str, headers: dict, payload: dict | None, timeout: int):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    for key, value in headers.items():
        req.add_header(key, value)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            return exc.code, json.loads(body) if body else {}
        except ValueError:
            return exc.code, {}


async def _frps_get(path: str):
    if not _configured():
        raise HTTPException(503, "frps 管理接口未配置（HB_FRP_USERNAME / HB_FRP_PASSWORD）")
    auth = base64.b64encode(f"{API_USER}:{API_PASS}".encode()).decode()
    try:
        status, data = await asyncio.to_thread(_request_sync, "GET", f"{API_URL}{path}", {"Authorization": f"Basic {auth}"}, None, 8)
    except OSError as exc:
        raise HTTPException(502, f"frps 管理接口不可达：{exc.__class__.__name__}") from exc
    if status != 200:
        raise HTTPException(502, f"frps 管理接口返回 {status}")
    return data


async def _helper(method: str, path: str, payload: dict | None = None):
    if not HELPER_TOKEN:
        raise HTTPException(503, "frp 宿主机助手未配置（HB_FRP_HELPER_TOKEN），限端口/踢连接不可用")
    try:
        status, data = await asyncio.to_thread(
            _request_sync, method, f"{HELPER_URL}{path}", {"Authorization": f"Bearer {HELPER_TOKEN}"}, payload, 90
        )
    except OSError as exc:
        raise HTTPException(502, f"frp 宿主机助手不可达：{exc.__class__.__name__}") from exc
    if status != 200:
        raise HTTPException(status if status in (401, 422) else 502, data.get("error", "助手执行失败"))
    return data


def parse_allow_ports_str(value: str) -> list[dict]:
    ports = []
    for part in (value or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, end = part.split("-", 1)
            ports.append({"start": int(start), "end": int(end)})
        else:
            ports.append({"start": int(part), "end": int(part)})
    return ports


def port_allowed(port: int, allow_ports: list[dict]) -> bool:
    return any(p["start"] <= port <= p["end"] for p in allow_ports)


def frpc_snippet(mapping: FrpMapping) -> str:
    return (
        f"# frpc.toml 追加（服务端 {SERVER_ADDR}:{SERVER_PORT}，auth token 与 frps 一致）\n"
        f"[[proxies]]\n"
        f'name = "{mapping.name}"\n'
        f'type = "{mapping.proxy_type}"\n'
        f'localIP = "{mapping.local_ip}"\n'
        f"localPort = {mapping.local_port}\n"
        f"remotePort = {mapping.remote_port}\n"
    )


def public_entry(remote_port: int | None) -> str:
    return f"{SERVER_ADDR}:{remote_port}" if remote_port else SERVER_ADDR


def mapping_view(mapping: FrpMapping, live: dict | None, domains: list[str] | None = None, client: dict | None = None) -> dict:
    domains = domains or ([mapping.domain] if mapping.domain else [])
    domain = mapping.domain or (domains[0] if domains else "")
    return {
        "id": mapping.id,
        "name": mapping.name,
        "proxy_type": mapping.proxy_type,
        "local_ip": mapping.local_ip,
        "local_port": mapping.local_port,
        "remote_port": mapping.remote_port,
        "domain": domain,
        "domains": domains,
        "public_entry": public_entry(mapping.remote_port),
        "note": mapping.note,
        "registered": True,
        "live": live,
        "active": bool(live and live.get("status") == "online"),
        "client": client,
        "snippet": frpc_snippet(mapping),
    }


async def overview(db: AsyncSession) -> dict:
    server = await _frps_get("/api/serverinfo")
    clients = await _frps_get("/api/clients")
    live_proxies: list[dict] = []
    for proxy_type in PROXY_TYPES:
        data = await _frps_get(f"/api/proxy/{proxy_type}")
        for proxy in data.get("proxies", []):
            conf = proxy.get("conf") or {}
            live_proxies.append(
                {
                    "name": proxy.get("name"),
                    "proxy_type": conf.get("type", proxy_type),
                    "remote_port": conf.get("remotePort"),
                    "local_ip": conf.get("localIP"),
                    "local_port": conf.get("localPort"),
                    "status": proxy.get("status"),
                    "cur_conns": proxy.get("curConns", 0),
                    "today_traffic_in": proxy.get("todayTrafficIn", 0),
                    "today_traffic_out": proxy.get("todayTrafficOut", 0),
                    "last_start_time": proxy.get("lastStartTime"),
                    "client_id": proxy.get("clientID"),
                }
            )
    live_by_name = {p["name"]: p for p in live_proxies}
    clients_view = [
        {
            "client_id": c.get("clientID"),
            "hostname": c.get("hostname"),
            "version": c.get("version"),
            "client_ip": c.get("clientIP"),
            "online": c.get("online", False),
            "first_connected_at": c.get("firstConnectedAt"),
            "last_connected_at": c.get("lastConnectedAt"),
        }
        for c in clients
    ]
    client_by_id = {c["client_id"]: c for c in clients_view if c["client_id"]}
    # Domains come from the host Caddyfile via the helper (domain -> upstream
    # port only). Ledger domain wins; Caddy fills in for unregistered rows.
    domains_by_port: dict[int, list[str]] = {}
    try:
        routes = await _helper("GET", "/caddy-routes")
        for route in routes.get("routes", []):
            domains_by_port.setdefault(route["upstream_port"], []).append(route["domain"])
    except HTTPException:
        pass

    def domains_for(remote_port, ledger_domain=""):
        found = domains_by_port.get(remote_port or -1, [])
        if ledger_domain and ledger_domain not in found:
            return [ledger_domain, *found]
        return found

    rows = (await db.execute(select(FrpMapping).order_by(FrpMapping.remote_port))).scalars().all()
    mappings = [
        mapping_view(
            row,
            live_by_name.get(row.name),
            domains_for(row.remote_port, row.domain),
            client_by_id.get((live_by_name.get(row.name) or {}).get("client_id")),
        )
        for row in rows
    ]
    registered_names = {row.name for row in rows}
    for proxy in live_proxies:
        if proxy["name"] not in registered_names:
            domains = domains_for(proxy["remote_port"])
            domain = domains[0] if domains else ""
            mappings.append(
                {
                    "id": None,
                    "name": proxy["name"],
                    "proxy_type": proxy["proxy_type"],
                    "local_ip": proxy["local_ip"],
                    "local_port": proxy["local_port"],
                    "remote_port": proxy["remote_port"],
                    "domain": domain,
                    "domains": domains,
                    "public_entry": public_entry(proxy["remote_port"]),
                    "note": "",
                    "registered": False,
                    "live": proxy,
                    "active": proxy["status"] == "online",
                    "client": client_by_id.get(proxy.get("client_id")),
                    "snippet": "",
                }
            )
    mappings.sort(key=lambda m: m["remote_port"] or 0)
    allow_ports = parse_allow_ports_str(server.get("allowPortsStr", ""))
    helper_ok = True
    try:
        config = await _helper("GET", "/config")
        allow_ports = config.get("allow_ports", allow_ports)
    except HTTPException:
        helper_ok = False
    return {
        "server": {
            "version": server.get("version"),
            "bind_port": server.get("bindPort"),
            "client_counts": server.get("clientCounts", 0),
            "cur_conns": server.get("curConns", 0),
            "total_traffic_in": server.get("totalTrafficIn", 0),
            "total_traffic_out": server.get("totalTrafficOut", 0),
            "proxy_type_count": server.get("proxyTypeCount", {}),
        },
        "clients": clients_view,
        "mappings": mappings,
        "allow_ports": allow_ports,
        "helper_ok": helper_ok,
    }


async def create_mapping(db: AsyncSession, payload) -> dict:
    name = payload.name.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
        raise HTTPException(422, "名称只能用字母、数字、- _ . 且以字母或数字开头")
    if payload.proxy_type not in PROXY_TYPES:
        raise HTTPException(422, "类型只能是 tcp 或 udp")
    server = await _frps_get("/api/serverinfo")
    allow_ports = parse_allow_ports_str(server.get("allowPortsStr", ""))
    if allow_ports and not port_allowed(payload.remote_port, allow_ports):
        raise HTTPException(422, f"远程端口 {payload.remote_port} 不在白名单内，先在端口白名单里放行")
    existing = (
        await db.execute(select(FrpMapping).where((FrpMapping.name == name) | (FrpMapping.remote_port == payload.remote_port)))
    ).scalars().first()
    if existing:
        raise HTTPException(409, "名称或远程端口已在台账中")
    for proxy_type in PROXY_TYPES:
        data = await _frps_get(f"/api/proxy/{proxy_type}")
        for proxy in data.get("proxies", []):
            conf = proxy.get("conf") or {}
            if proxy.get("name") == name:
                raise HTTPException(409, "frps 上已有同名代理")
            if conf.get("remotePort") == payload.remote_port and proxy.get("status") == "online":
                raise HTTPException(409, f"远程端口 {payload.remote_port} 已被代理 {proxy.get('name')} 占用")
    mapping = FrpMapping(
        name=name,
        proxy_type=payload.proxy_type,
        local_ip=payload.local_ip.strip() or "127.0.0.1",
        local_port=payload.local_port,
        remote_port=payload.remote_port,
        domain=payload.domain.strip(),
        note=payload.note.strip(),
    )
    db.add(mapping)
    await db.commit()
    await db.refresh(mapping)
    firewall = None
    try:
        firewall = await _helper("POST", "/open-port", {"port": mapping.remote_port, "protocol": mapping.proxy_type})
    except HTTPException as exc:
        firewall = {"error": exc.detail}
    view = mapping_view(mapping, None)
    view["firewall"] = firewall
    return view


async def register_existing_mapping(db: AsyncSession, payload) -> dict:
    """Ledger an already-live frps proxy (no conflict/firewall checks)."""
    name = payload.name.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
        raise HTTPException(422, "名称只能用字母、数字、- _ . 且以字母或数字开头")
    if payload.proxy_type not in PROXY_TYPES:
        raise HTTPException(422, "类型只能是 tcp 或 udp")
    existing = (
        await db.execute(select(FrpMapping).where((FrpMapping.name == name) | (FrpMapping.remote_port == payload.remote_port)))
    ).scalars().first()
    if existing:
        raise HTTPException(409, "名称或远程端口已在台账中")
    mapping = FrpMapping(
        name=name,
        proxy_type=payload.proxy_type,
        local_ip=payload.local_ip.strip() or "127.0.0.1",
        local_port=payload.local_port,
        remote_port=payload.remote_port,
        domain=payload.domain.strip(),
        note=payload.note.strip(),
    )
    db.add(mapping)
    await db.commit()
    await db.refresh(mapping)
    return mapping_view(mapping, None)


async def update_mapping(db: AsyncSession, mapping_id: int, payload) -> dict:
    mapping = await db.get(FrpMapping, mapping_id)
    if not mapping:
        raise HTTPException(404, "台账记录不存在")
    frpc_changed = False
    if payload.name is not None and payload.name.strip() != mapping.name:
        name = payload.name.strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
            raise HTTPException(422, "名称只能用字母、数字、- _ . 且以字母或数字开头")
        clash = (await db.execute(select(FrpMapping).where(FrpMapping.name == name, FrpMapping.id != mapping_id))).scalars().first()
        if clash:
            raise HTTPException(409, "名称已在台账中")
        mapping.name = name
        frpc_changed = True
    if payload.proxy_type is not None and payload.proxy_type != mapping.proxy_type:
        if payload.proxy_type not in PROXY_TYPES:
            raise HTTPException(422, "类型只能是 tcp 或 udp")
        mapping.proxy_type = payload.proxy_type
        frpc_changed = True
    if payload.remote_port is not None and payload.remote_port != mapping.remote_port:
        server = await _frps_get("/api/serverinfo")
        allow_ports = parse_allow_ports_str(server.get("allowPortsStr", ""))
        if allow_ports and not port_allowed(payload.remote_port, allow_ports):
            raise HTTPException(422, f"远程端口 {payload.remote_port} 不在白名单内，先在端口白名单里放行")
        clash = (
            await db.execute(select(FrpMapping).where(FrpMapping.remote_port == payload.remote_port, FrpMapping.id != mapping_id))
        ).scalars().first()
        if clash:
            raise HTTPException(409, "远程端口已在台账中")
        mapping.remote_port = payload.remote_port
        frpc_changed = True
    if payload.local_ip is not None and (payload.local_ip.strip() or "127.0.0.1") != mapping.local_ip:
        mapping.local_ip = payload.local_ip.strip() or "127.0.0.1"
        frpc_changed = True
    if payload.local_port is not None and payload.local_port != mapping.local_port:
        mapping.local_port = payload.local_port
        frpc_changed = True
    if payload.domain is not None:
        mapping.domain = payload.domain.strip()
    if payload.note is not None:
        mapping.note = payload.note.strip()
    await db.commit()
    await db.refresh(mapping)
    view = mapping_view(mapping, None)
    view["frpc_changed"] = frpc_changed
    if frpc_changed:
        try:
            view["firewall"] = await _helper("POST", "/open-port", {"port": mapping.remote_port, "protocol": mapping.proxy_type})
        except HTTPException as exc:
            view["firewall"] = {"error": exc.detail}
        view["note_frpc"] = "frpc 侧配置已变化：把更新后的配置片段贴回 NAS 的 frpc 配置并重载，旧片段对应条目替换掉，映射才会按新配置生效"
    return view


async def delete_mapping(db: AsyncSession, mapping_id: int) -> dict:
    mapping = await db.get(FrpMapping, mapping_id)
    if not mapping:
        raise HTTPException(404, "台账记录不存在")
    await db.delete(mapping)
    await db.commit()
    return {"deleted": mapping_id, "note": "只删台账；frpc 侧配置需自行移除，映射才会真正下线"}


async def set_allow_ports(payload) -> dict:
    ports = [{"start": p.start, "end": p.end} for p in payload.allow_ports]
    return await _helper("POST", "/allow-ports", {"allow_ports": ports})


async def kick(payload) -> dict:
    body = {"kind": payload.kind}
    if payload.kind == "proxy":
        if not payload.remote_port:
            raise HTTPException(422, "踢代理连接需要 remote_port")
        body["remote_port"] = payload.remote_port
    elif payload.kind == "client":
        if not payload.ip:
            raise HTTPException(422, "踢客户端需要 ip")
        body["ip"] = payload.ip
    else:
        raise HTTPException(422, "kind 只能是 proxy 或 client")
    result = await _helper("POST", "/kick", body)
    result["note"] = "已重启 frps 断开当前连接；frpc 会自动重连，全部穿透短暂中断后恢复，映射不下线"
    return result


async def clear_offline() -> dict:
    if not _configured():
        raise HTTPException(503, "frps 管理接口未配置")
    auth = base64.b64encode(f"{API_USER}:{API_PASS}".encode()).decode()
    status, _ = await asyncio.to_thread(
        _request_sync, "DELETE", f"{API_URL}/api/proxies?status=offline", {"Authorization": f"Basic {auth}"}, None, 8
    )
    if status != 200:
        raise HTTPException(502, f"frps 返回 {status}")
    return {"cleared": True}
