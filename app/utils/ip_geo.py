"""HB custom: offline IP -> location lookup via ljxi/GeoCN.

Data: GeoCN.mmdb (mainland-China IPv4+IPv6, some IPs precise to district),
downloaded into the image at build time (see Dockerfile). Records look like
{'division_code': 410105, 'isp': '联通'} where division_code is a GB/T 2260
administrative code; names come from area_codes.txt next to this file
(source: ljxi/GeoCN data/full.txt).

Everything here is best-effort: a missing mmdb, a missing maxminddb package,
a non-mainland IP or any lookup error returns None instead of raising, so
the admin lists keep working without location data.

Path override: HB_GEOCN_MMDB. Otherwise the auto-updated copy in the
persistent data volume (<HB_PERSIST_DIR>/geocn/GeoCN.mmdb, default
/var/lib/pasarguard/geocn/GeoCN.mmdb, see app/utils/geocn_update.py) wins
over the image-bundled /code/data/GeoCN.mmdb; falls back to
<repo>/data/GeoCN.mmdb for local runs. reload() hot-swaps the reader after
an update without a restart.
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
# Version baked into the image by the Dockerfile (GEOCN_VERSION build arg).
BUNDLED_VERSION = "v26.4.19"


def persist_dir() -> Path:
    return Path(os.environ.get("HB_PERSIST_DIR", "").strip() or "/var/lib/pasarguard")


def persistent_mmdb_path() -> Path:
    return persist_dir() / "geocn" / "GeoCN.mmdb"

_lock = threading.Lock()
_reader = None
_reader_tried = False
_area_codes: dict[str, str] | None = None


def _mmdb_path() -> str:
    env = os.environ.get("HB_GEOCN_MMDB", "").strip()
    if env:
        return env
    persistent = persistent_mmdb_path()
    if persistent.exists():
        return str(persistent)
    if os.path.exists(_DEFAULT_MMDB):
        return _DEFAULT_MMDB
    local = Path(__file__).resolve().parents[2] / "data" / "GeoCN.mmdb"
    return str(local)


def current_path() -> str:
    return _mmdb_path()


def reload() -> bool:
    """Drop the cached reader/results so the next lookup reopens the mmdb.

    Called after an auto-update replaced the persistent file. Returns True
    if a reader could be opened right away.
    """
    global _reader, _reader_tried
    with _lock:
        old, _reader, _reader_tried = _reader, None, False
    _lookup_detail_cached.cache_clear()
    if old is not None:
        try:
            old.close()
        except Exception:
            pass
    return _get_reader() is not None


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


def _detail_from_record(record: dict) -> dict:
    """Structured fields from a GeoCN record; names may be None."""
    code = str(record.get("division_code") or "").strip()
    province = city = district = None
    if len(code) == 6 and code.isdigit():
        codes = _get_area_codes()
        province = codes.get(code[:2] + "0000")
        city = codes.get(code[:4] + "00")
        district = codes.get(code)
        # xx0100-style records repeat the city as the district; drop the
        # duplicate so callers do not show 郑州市 郑州市.
        if district == city:
            district = None
    return {
        "province": province,
        "city": city,
        "district": district,
        "isp": str(record.get("isp") or "").strip() or None,
        "type": str(record.get("type") or "").strip() or None,
        "internal": False,
    }


def _format_detail(detail: dict) -> str | None:
    parts: list[str] = []
    for name in (detail.get("province"), detail.get("city"), detail.get("district")):
        # Skip duplicates: 北京市/北京市/朝阳区 -> 北京市 朝阳区.
        if name and name not in parts:
            parts.append(name)
    location = " ".join(parts)
    suffix = " ".join(p for p in (detail.get("isp"), detail.get("type")) if p)
    if location and suffix:
        return f"{location} · {suffix}"
    return location or suffix or None


@lru_cache(maxsize=4096)
def _lookup_detail_cached(ip: str) -> tuple | None:
    """Cached as a tuple of items (dicts are not hashable for lru_cache
    return sharing; callers get a fresh dict from lookup_detail)."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_unspecified:
        return (("province", None), ("city", None), ("district", None), ("isp", None), ("type", None), ("internal", True))
    reader = _get_reader()
    if reader is None:
        return None
    try:
        record = reader.get(ip)
    except Exception:
        return None
    if not record or not isinstance(record, dict):
        return None
    return tuple(_detail_from_record(record).items())


def lookup_detail(ip: str | None) -> dict | None:
    """Structured lookup: {province, city, district, isp, type, internal}.

    Names/isp/type may be None individually. Internal/reserved IPs return a
    dict with internal=True and the rest None. Unknown/non-mainland IPs,
    invalid input and a missing mmdb return None.
    """
    if not ip or not isinstance(ip, str):
        return None
    cached = _lookup_detail_cached(ip.strip())
    return dict(cached) if cached is not None else None


def lookup(ip: str | None) -> str | None:
    """Return e.g. '河南省 郑州市 金水区 · 联通', '内网', or None."""
    detail = lookup_detail(ip)
    if detail is None:
        return None
    if detail.get("internal"):
        return "内网"
    return _format_detail(detail)
