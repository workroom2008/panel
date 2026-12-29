"""HB custom: external (third-party) nodes merged into subscriptions.

Nodes are stored once in the ``external_nodes`` table as Clash proxy
dicts and rendered into both Clash YAML and standard links (v2rayNG /
v2rayA base64), so the two formats can never drift apart. Credentials
live only in the panel DB.
"""

from urllib.parse import quote, urlencode

from sqlalchemy import select

from app.db import GetDB
from app.db.models import ExternalNode


async def load_external_nodes() -> list[dict]:
    try:
        async with GetDB() as db:
            rows = (
                await db.execute(
                    select(ExternalNode)
                    .where(ExternalNode.enabled == 1)
                    .order_by(ExternalNode.sort, ExternalNode.id)
                )
            ).scalars().all()
    except Exception:
        return []
    nodes = []
    for row in rows:
        cfg = dict(row.config or {})
        cfg["name"] = row.name
        if cfg.get("server") and cfg.get("port"):
            nodes.append(cfg)
    return nodes


def external_clash_proxy(cfg: dict) -> dict:
    proxy = {k: v for k, v in cfg.items() if v not in (None, "")}
    proxy.setdefault("type", "vless")
    proxy.setdefault("udp", True)
    return proxy


def external_node_link(cfg: dict) -> str | None:
    """Convert a Clash proxy dict to a share link (vless/ss/trojan)."""
    ptype = str(cfg.get("type", "vless")).lower()
    name = quote(str(cfg.get("name", "external")), safe="")
    server = cfg.get("server")
    port = cfg.get("port")
    if not server or not port:
        return None
    if ptype == "shadowsocks":
        import base64

        userinfo = base64.urlsafe_b64encode(
            f"{cfg.get('cipher', 'aes-256-gcm')}:{cfg.get('password', '')}".encode()
        ).decode().rstrip("=")
        return f"ss://{userinfo}@{server}:{port}#{name}"
    if ptype not in ("vless", "trojan"):
        return None
    credential = cfg.get("uuid") if ptype == "vless" else cfg.get("password")
    if not credential:
        return None
    params: dict[str, str] = {}
    if ptype == "vless":
        params["encryption"] = cfg.get("encryption", "none")
        if cfg.get("flow"):
            params["flow"] = cfg["flow"]
    network = cfg.get("network", "tcp")
    params["type"] = network
    reality = cfg.get("reality-opts") or {}
    if reality.get("public-key"):
        params["security"] = "reality"
        params["pbk"] = reality["public-key"]
        if reality.get("short-id"):
            params["sid"] = reality["short-id"]
        if cfg.get("client-fingerprint"):
            params["fp"] = cfg["client-fingerprint"]
        if cfg.get("servername"):
            params["sni"] = cfg["servername"]
    elif cfg.get("tls"):
        params["security"] = "tls"
        if cfg.get("servername"):
            params["sni"] = cfg["servername"]
        if cfg.get("client-fingerprint"):
            params["fp"] = cfg["client-fingerprint"]
        if cfg.get("skip-cert-verify"):
            params["allowInsecure"] = "1"
    else:
        params["security"] = "none"
    if network == "ws":
        ws = cfg.get("ws-opts") or {}
        if ws.get("path"):
            params["path"] = ws["path"]
        host = (ws.get("headers") or {}).get("Host")
        if host:
            params["host"] = host
    elif network == "grpc":
        grpc = cfg.get("grpc-opts") or {}
        if grpc.get("grpc-service-name"):
            params["serviceName"] = grpc["grpc-service-name"]
    return f"{ptype}://{credential}@{server}:{port}?{urlencode(params)}#{name}"
