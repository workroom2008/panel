"""HB custom: offline IP -> location lookup via ljxi/GeoCN.

Data: GeoCN.mmdb (mainland-China IPv4+IPv6, some IPs precise to district),
downloaded into the image at build time (see Dockerfile). Records look like
{'division_code': 410105, 'isp': '联通'} where division_code is a GB/T 2260
administrative code; names come from area_codes.txt next to this file
(source: ljxi/GeoCN data/full.txt).

Everything here is best-effort: a missing mmdb, a missing maxminddb package,
a non-mainland IP or any lookup error returns None instead of raising, so
the admin lists keep working without location data.

Path override: HB_GEOCN_MMDB (default /code/data/GeoCN.mmdb, matching the
Dockerfile; falls back to <repo>/data/GeoCN.mmdb for local runs).
"""

import ipaddress
import logging
import os
import threading
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger("IpGeo")

_AREA_CODES_FILE = Path(__file__).with_name("area_codes.txt")
_DEFAULT_MMDB = "/code/data/GeoCN.mmdb"

_lock = threading.Lock()
_reader = None
_reader_tried = False
_area_codes: dict[str, str] | None = None


def _mmdb_path() -> str:
    env = os.environ.get("HB_GEOCN_MMDB", "").strip()
    if env:
        return env
    if os.path.exists(_DEFAULT_MMDB):
        return _DEFAULT_MMDB
    local = Path(__file__).resolve().parents[2] / "data" / "GeoCN.mmdb"
    return str(local)


def _get_reader():
    global _reader, _reader_tried
    if _reader_tried:
        return _reader
    with _lock:
        if _reader_tried:
            return _reader
        _reader_tried = True
        path = _mmdb_path()
        try:
            import maxminddb

            _reader = maxminddb.open_database(path)
            logger.info("GeoCN mmdb loaded from %s", path)
        except Exception as err:  # missing file/package: degrade silently
            logger.warning("GeoCN mmdb unavailable (%s): %s", path, err)
            _reader = None
    return _reader


def _get_area_codes() -> dict[str, str]:
    global _area_codes
    if _area_codes is not None:
        return _area_codes
    codes: dict[str, str] = {}
    try:
        for line in _AREA_CODES_FILE.read_text(encoding="utf-8").splitlines():
            code, _, name = line.partition("\t")
            code, name = code.strip(), name.strip()
            if code.isdigit() and name:
                codes[code] = name
    except Exception as err:
        logger.warning("area_codes.txt unavailable: %s", err)
    _area_codes = codes
    return codes


def _format_location(record: dict) -> str | None:
    code = str(record.get("division_code") or "").strip()
    parts: list[str] = []
    if len(code) == 6 and code.isdigit():
        codes = _get_area_codes()
        for candidate in (code[:2] + "0000", code[:4] + "00", code):
            name = codes.get(candidate)
            # Skip duplicates: 北京市/北京市/朝阳区 -> 北京市 朝阳区;
            # also skip a district-level code that is really the city
            # itself (xx0100 style records repeat the city name).
            if name and name not in parts:
                parts.append(name)
    location = " ".join(parts)
    isp = str(record.get("isp") or "").strip()
    net_type = str(record.get("type") or "").strip()
    suffix = " ".join(p for p in (isp, net_type) if p)
    if location and suffix:
        return f"{location} · {suffix}"
    return location or suffix or None


@lru_cache(maxsize=4096)
def _lookup_cached(ip: str) -> str | None:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_unspecified:
        return "内网"
    reader = _get_reader()
    if reader is None:
        return None
    try:
        record = reader.get(ip)
    except Exception:
        return None
    if not record or not isinstance(record, dict):
        return None
    return _format_location(record)


def lookup(ip: str | None) -> str | None:
    """Return e.g. '河南省 郑州市 金水区 · 联通', '内网', or None."""
    if not ip or not isinstance(ip, str):
        return None
    return _lookup_cached(ip.strip())
