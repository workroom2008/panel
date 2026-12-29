#!/usr/bin/env python3
"""HB frps host helper.

frps' own dashboard API is read-only apart from clearing offline proxies:
it cannot edit allowPorts, restart frps, open firewall ports, or drop live
connections. This tiny stdlib-only service runs on the frps host (loopback
only, bearer-token auth) and performs exactly those four actions for the
panel backend. It never exposes the frps auth token.

Environment:
  HB_FRP_HELPER_TOKEN  required bearer token
  HB_FRP_HELPER_PORT   listen port (default 17501, loopback only)
  FRPS_TOML            frps config path (default /etc/frp/frps.toml)
  FRPS_BIN             frps binary (default /usr/local/bin/frps)
  FRPS_SERVICE         systemd unit name (default frps)
  CADDYFILE            Caddy config path for domain lookup (default /etc/caddy/Caddyfile)
"""

import hmac
import json
import os
import re
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("HB_FRP_HELPER_TOKEN", "")
PORT = int(os.environ.get("HB_FRP_HELPER_PORT", "17501"))
FRPS_TOML = os.environ.get("FRPS_TOML", "/etc/frp/frps.toml")
FRPS_BIN = os.environ.get("FRPS_BIN", "/usr/local/bin/frps")
FRPS_SERVICE = os.environ.get("FRPS_SERVICE", "frps")
CADDYFILE = os.environ.get("CADDYFILE", "/etc/caddy/Caddyfile")


def run(cmd, timeout=30):
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def read_config():
    with open(FRPS_TOML, encoding="utf-8") as fh:
        return fh.read()


def parse_allow_ports(text):
    match = re.search(r"(?m)^allowPorts\s*=\s*\[(.*?)\]\s*$", text)
    if not match:
        return []
    ports = []
    for block in re.findall(r"\{([^}]*)\}", match.group(1)):
        ranged = re.search(r"start\s*=\s*(\d+)\s*,\s*end\s*=\s*(\d+)", block)
        single = re.search(r"single\s*=\s*(\d+)", block)
        if ranged:
            ports.append({"start": int(ranged.group(1)), "end": int(ranged.group(2))})
        elif single:
            ports.append({"start": int(single.group(1)), "end": int(single.group(1))})
    return ports


def parse_bind_port(text):
    match = re.search(r"(?m)^bindPort\s*=\s*(\d+)", text)
    return int(match.group(1)) if match else 7000


def validate_allow_ports(raw):
    if not isinstance(raw, list) or not raw or len(raw) > 50:
        raise ValueError("allow_ports must be a non-empty list")
    ports = []
    for item in raw:
        start, end = int(item["start"]), int(item["end"])
        if not (1 <= start <= end <= 65535):
            raise ValueError(f"invalid port range {start}-{end}")
        ports.append({"start": start, "end": end})
    return ports


def set_allow_ports(ports):
    text = read_config()
    rendered = ", ".join(
        f"{{ single = {p['start']} }}" if p["start"] == p["end"] else f"{{ start = {p['start']}, end = {p['end']} }}"
        for p in ports
    )
    line = f"allowPorts = [{rendered}]"
    if re.search(r"(?m)^allowPorts\s*=.*$", text):
        text = re.sub(r"(?m)^allowPorts\s*=.*$", line, text, count=1)
    else:
        text = text.rstrip() + "\n" + line + "\n"
    backup = FRPS_TOML + ".bak-helper"
    with open(backup, "w", encoding="utf-8") as fh:
        fh.write(read_config())
    with open(FRPS_TOML, "w", encoding="utf-8") as fh:
        fh.write(text)
    code, out = run([FRPS_BIN, "verify", "-c", FRPS_TOML])
    if code != 0:
        with open(backup, encoding="utf-8") as fh:
            original = fh.read()
        with open(FRPS_TOML, "w", encoding="utf-8") as fh:
            fh.write(original)
        raise RuntimeError(f"frps verify failed, config restored: {out[:300]}")
    code, out = run(["systemctl", "restart", FRPS_SERVICE], timeout=60)
    if code != 0:
        raise RuntimeError(f"frps restart failed: {out[:300]}")
    return ports


def open_firewall_port(port, protocol):
    if protocol not in ("tcp", "udp"):
        raise ValueError("protocol must be tcp or udp")
    if not (1 <= port <= 65535):
        raise ValueError("invalid port")
    spec = f"{port}/{protocol}"
    results = {}
    for args in (["firewall-cmd", "--permanent", f"--add-port={spec}"], ["firewall-cmd", f"--add-port={spec}"]):
        code, out = run(args)
        results[" ".join(args[1:])] = out or str(code)
    return results


def kick(payload):
    """Drop live connections by restarting frps.

    frps has no kick API, and ss -K needs CONFIG_INET_DIAG_DESTROY which
    many cloud kernels disable (verified on Oracle UEK). Restarting frps
    drops every control/user connection; frpc reconnects and re-registers
    all proxies within seconds. The kind/port/ip fields are kept for
    auditing and future per-connection support.
    """
    kind = payload.get("kind")
    if kind == "proxy":
        port = int(payload["remote_port"])
        if not (1 <= port <= 65535):
            raise ValueError("invalid remote_port")
        detail = {"kind": kind, "remote_port": port}
    elif kind == "client":
        ip = str(payload["ip"])
        if not re.fullmatch(r"[0-9a-fA-F:.]+", ip):
            raise ValueError("invalid ip")
        detail = {"kind": kind, "ip": ip}
    else:
        raise ValueError("kind must be proxy or client")
    code, out = run(["systemctl", "restart", FRPS_SERVICE], timeout=60)
    if code != 0:
        raise RuntimeError(f"frps restart failed: {out[:300]}")
    detail["method"] = "frps-restart"
    return detail


def caddy_routes():
    """Map reverse-proxy upstream ports to site domains from the Caddyfile.

    Only domain -> port pairs leave this service; the rest of the config
    (which may hold other site details) is never returned.
    """
    try:
        with open(CADDYFILE, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return []
    routes = []
    # Site blocks: "domain[, domain2] { ... reverse_proxy host:port ... }"
    for header, body in re.findall(r"(?m)^([^\s{#][^{]*)\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", text):
        domains = []
        for part in header.split(","):
            part = part.strip().split()[0] if part.strip() else ""
            part = re.sub(r"^https?://", "", part).split(":")[0].strip()
            if part and "." in part and not part.startswith("*"):
                domains.append(part)
        if not domains:
            continue
        for upstream in re.findall(r"reverse_proxy\s+(?:https?://)?[\w.\[\]-]+:(\d+)", body):
            for domain in domains:
                routes.append({"domain": domain, "upstream_port": int(upstream)})
    return routes


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep journal quiet, no tokens in logs
        pass

    def _send(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authed(self):
        header = self.headers.get("Authorization", "")
        return bool(TOKEN) and hmac.compare_digest(header, f"Bearer {TOKEN}")

    def do_GET(self):
        if self.path == "/healthz":
            return self._send(200, {"ok": True})
        if not self._authed():
            return self._send(401, {"error": "unauthorized"})
        if self.path == "/caddy-routes":
            return self._send(200, {"routes": caddy_routes()})
        if self.path == "/config":
            text = read_config()
            return self._send(200, {"bind_port": parse_bind_port(text), "allow_ports": parse_allow_ports(text)})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._authed():
            return self._send(401, {"error": "unauthorized"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/allow-ports":
                ports = set_allow_ports(validate_allow_ports(payload.get("allow_ports")))
                return self._send(200, {"allow_ports": ports, "restarted": True})
            if self.path == "/open-port":
                return self._send(200, {"result": open_firewall_port(int(payload["port"]), str(payload.get("protocol", "tcp")))})
            if self.path == "/kick":
                return self._send(200, kick(payload))
            return self._send(404, {"error": "not found"})
        except (ValueError, KeyError, TypeError) as exc:
            return self._send(422, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - report to panel, keep serving
            return self._send(500, {"error": str(exc)[:500]})


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("HB_FRP_HELPER_TOKEN is required")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
