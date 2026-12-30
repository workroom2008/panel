"""HB custom: auto-update the offline GeoCN IP location database.

Checks GitHub (ljxi/GeoCN) for a newer release on the configured interval
(General settings -> geocn, default on / every 7 days) and, when one exists,
downloads GeoCN.mmdb into the persistent data volume
(<HB_PERSIST_DIR>/geocn/GeoCN.mmdb), validates it, atomically replaces the
old copy and hot-reloads app.utils.ip_geo. The image-bundled copy stays as
fallback; nothing here ever raises into callers -- failures are logged and
recorded in the state file next to the mmdb.
"""

import asyncio
import json
import logging
import os
import re
import threading
import urllib.request
from datetime import UTC, datetime as dt
from pathlib import Path

from app.utils import ip_geo

logger = logging.getLogger("GeoCNUpdate")

RELEASE_API = "https://api.github.com/repos/ljxi/GeoCN/releases/latest"
ASSET_NAME = "GeoCN.mmdb"
_USER_AGENT = "PasarGuard-HB-GeoCN-Updater"
_MIN_SIZE = 1024 * 1024  # real file is ~9MB; anything tiny is an error page
# A mainland IP that must resolve in any sane GeoCN build (validation probe).
_PROBE_IP = "222.137.1.1"

_lock = threading.Lock()


def _state_file() -> Path:
    return ip_geo.persist_dir() / "geocn" / "state.json"


def _read_state() -> dict:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_state(state: dict) -> None:
    try:
        path = _state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as err:
        logger.warning("GeoCN state write failed: %s", err)


def _version_key(tag: str | None) -> tuple[int, ...]:
    """'v26.4.19' -> (26, 4, 19); unparseable -> () (sorts oldest)."""
    nums = re.findall(r"\d+", tag or "")
    return tuple(int(n) for n in nums)


def current_version() -> str:
    state = _read_state()
    if ip_geo.persistent_mmdb_path().exists() and state.get("version"):
        return str(state["version"])
    return ip_geo.BUNDLED_VERSION


def status() -> dict:
    state = _read_state()
    return {
        "version": current_version(),
        "bundled_version": ip_geo.BUNDLED_VERSION,
        "path": ip_geo.current_path(),
        "last_check": state.get("last_check"),
        "last_update": state.get("last_update"),
        "last_result": state.get("last_result"),
        "latest_seen": state.get("latest_seen"),
    }


def _fetch_latest() -> tuple[str, str]:
    """Return (tag, download_url) of the latest release. Raises on error."""
    req = urllib.request.Request(
        RELEASE_API,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "").strip()
    url = ""
    for asset in data.get("assets") or []:
        if asset.get("name") == ASSET_NAME:
            url = str(asset.get("browser_download_url") or "")
            break
    if not tag or not url:
        raise ValueError(f"release has no {ASSET_NAME} asset (tag={tag!r})")
    return tag, url


def _validate_mmdb(path: Path) -> None:
    """Raise unless the file is a usable GeoCN mmdb."""
    if path.stat().st_size < _MIN_SIZE:
        raise ValueError(f"downloaded file too small ({path.stat().st_size} bytes)")
    import maxminddb

    reader = maxminddb.open_database(str(path))
    try:
        record = reader.get(_PROBE_IP)
    finally:
        reader.close()
    if not record or not isinstance(record, dict) or not record.get("division_code"):
        raise ValueError(f"probe lookup {_PROBE_IP} returned {record!r}")


def _download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out:
        while chunk := resp.read(256 * 1024):
            out.write(chunk)


def check_and_update(force: bool = False) -> dict:
    """Sync check (run in a thread). Never raises; returns status + result."""
    with _lock:
        state = _read_state()
        now = dt.now(UTC).isoformat()
        state["last_check"] = now
        try:
            tag, url = _fetch_latest()
            state["latest_seen"] = tag
            if not force and _version_key(tag) <= _version_key(current_version()):
                state["last_result"] = f"already latest ({current_version()})"
                _write_state(state)
                return {**status(), "result": "up_to_date", "latest": tag}
            target = ip_geo.persistent_mmdb_path()
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".mmdb.tmp")
            try:
                _download(url, tmp)
                _validate_mmdb(tmp)
                os.replace(tmp, target)
            finally:
                tmp.unlink(missing_ok=True)
            state["version"] = tag
            state["last_update"] = now
            state["last_result"] = f"updated to {tag}"
            _write_state(state)
            ok = ip_geo.reload()
            logger.info("GeoCN updated to %s (reader reload ok=%s)", tag, ok)
            return {**status(), "result": "updated", "latest": tag}
        except Exception as err:  # network, rate limit, bad file: keep old data
            state["last_result"] = f"failed: {err}"[:300]
            _write_state(state)
            logger.warning("GeoCN update check failed: %s", err)
            return {**status(), "result": "failed", "error": str(err)[:300]}


async def check_and_update_async(force: bool = False) -> dict:
    return await asyncio.to_thread(check_and_update, force)


async def maybe_auto_update() -> None:
    """Scheduler entry: respect the settings toggle + interval."""
    try:
        from app.settings import general_settings

        conf = (await general_settings()).geocn
        if not conf.auto_update:
            return
        last = _read_state().get("last_check")
        if last:
            try:
                elapsed_days = (dt.now(UTC) - dt.fromisoformat(last)).total_seconds() / 86400
                if elapsed_days < conf.check_interval_days:
                    return
            except ValueError:
                pass
        await check_and_update_async()
    except Exception as err:
        logger.warning("GeoCN auto-update job failed: %s", err)
