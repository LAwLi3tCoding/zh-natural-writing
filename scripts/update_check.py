#!/usr/bin/env python3
"""Bounded, cached, read-only update check piggybacked on scripts/lint_zh.py.

Never downloads, installs, or modifies skill files. Stdlib-only, Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VERSION_PATH = ROOT / "version.json"
DEFAULT_MANIFEST_URL = "https://raw.githubusercontent.com/LAwLi3tCoding/zh-natural-writing/master/version.json"
DEFAULT_RELEASES_URL = "https://github.com/LAwLi3tCoding/zh-natural-writing/releases"

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
CHECK_TTL_SECONDS = 24 * 60 * 60
FIRST_FAILURE_BACKOFF_SECONDS = 6 * 60 * 60
LATER_FAILURE_BACKOFF_SECONDS = 24 * 60 * 60
SNOOZE_SECONDS = 7 * 24 * 60 * 60
HTTP_TIMEOUT_SECONDS = 2.5
MAX_RESPONSE_BYTES = 8 * 1024


def parse_semver(value: str) -> tuple[int, int, int] | None:
    match = SEMVER_RE.match(value.strip())
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def _iso_utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_cache_path() -> Path:
    return Path(
        os.environ.get(
            "ZH_WRITING_UPDATE_CACHE",
            str(Path.home() / ".cache" / "zh-natural-writing" / "update-state.json"),
        )
    )


def load_installed_release(version_path: Path = DEFAULT_VERSION_PATH) -> tuple[str | None, str]:
    try:
        data = json.loads(version_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, DEFAULT_RELEASES_URL
    if not isinstance(data, dict):
        return None, DEFAULT_RELEASES_URL
    version = data.get("version")
    releases_url = data.get("releasesUrl")
    ver_str = version.strip() if isinstance(version, str) and parse_semver(version) else None
    url_str = releases_url.strip() if isinstance(releases_url, str) and releases_url.startswith("https://") else DEFAULT_RELEASES_URL
    return ver_str, url_str


def _load_cache(cache_path: Path) -> dict:
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def _save_cache(cache_path: Path, state: dict) -> None:
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = cache_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        tmp_path.replace(cache_path)
    except OSError:
        # Cache writes are best-effort and must never interfere with linting.
        pass


def _fetch_remote_version(manifest_url: str, installed_version: str, timeout: float) -> str | None:
    req = urllib.request.Request(
        manifest_url,
        headers={"User-Agent": f"zh-natural-writing/{installed_version}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                return None
            payload = json.loads(raw.decode("utf-8"))
    except (OSError, urllib.error.URLError, ValueError, TimeoutError):
        return None
    if not isinstance(payload, dict):
        return None
    version = payload.get("version")
    if not isinstance(version, str) or parse_semver(version) is None:
        return None
    return version.strip()


def _apply_preference(state: dict, version: str, now: float) -> tuple[bool, str | None, str | None]:
    prefs = state.get("preferences")
    if not isinstance(prefs, dict):
        return True, None, None
    pref = prefs.get(version)
    if not isinstance(pref, dict):
        return True, None, None
    mode = pref.get("mode")
    if mode == "ignore":
        return False, "ignored", None
    if mode == "snooze":
        until = pref.get("until")
        if isinstance(until, (int, float)) and now < until:
            return False, "snoozed", _iso_utc(until)
    return True, None, None


def check_for_update(
    *,
    version_path: Path = DEFAULT_VERSION_PATH,
    cache_path: Path | None = None,
    manifest_url: str | None = None,
    timeout: float = HTTP_TIMEOUT_SECONDS,
    now: float | None = None,
) -> dict:
    installed_version, releases_url = load_installed_release(version_path)
    if os.environ.get("ZH_WRITING_UPDATE_CHECK_DISABLED") == "1":
        return {
            "status": "disabled",
            "installedVersion": installed_version,
            "noticeRequired": False,
        }

    installed_tuple = parse_semver(installed_version) if installed_version else None
    if installed_version is None or installed_tuple is None:
        return {
            "status": "unavailable",
            "installedVersion": installed_version,
            "noticeRequired": False,
            "reason": "missing-local-version",
        }

    resolved_cache = cache_path or default_cache_path()
    resolved_url = manifest_url or os.environ.get("ZH_WRITING_UPDATE_MANIFEST_URL", DEFAULT_MANIFEST_URL)
    ts = time.time() if now is None else now
    state = _load_cache(resolved_cache)

    next_check_at = state.get("nextCheckAt")
    cached_version = state.get("availableVersion")
    cached_checked_at = state.get("checkedAt")

    if isinstance(next_check_at, (int, float)) and ts < next_check_at:
        if isinstance(cached_version, str):
            cached_tuple = parse_semver(cached_version)
            if cached_tuple is not None and cached_tuple > installed_tuple:
                notice_required, reason, suppressed_until = _apply_preference(state, cached_version, ts)
                res = {
                    "status": "update_available",
                    "installedVersion": installed_version,
                    "availableVersion": cached_version,
                    "releasesUrl": releases_url,
                    "source": "cache",
                    "checkedAt": cached_checked_at,
                    "noticeRequired": notice_required,
                }
                if reason:
                    res["reason"] = reason
                if suppressed_until:
                    res["suppressedUntil"] = suppressed_until
                return res
            if cached_tuple is not None:
                return {
                    "status": "current",
                    "installedVersion": installed_version,
                    "availableVersion": cached_version,
                    "source": "cache",
                    "checkedAt": cached_checked_at,
                    "noticeRequired": False,
                }
        return {
            "status": "unavailable",
            "installedVersion": installed_version,
            "source": "cache",
            "noticeRequired": False,
            "reason": "backoff",
        }

    remote_version = _fetch_remote_version(resolved_url, installed_version, timeout)
    checked_iso = _iso_utc(ts)

    if remote_version is None:
        failures = int(state.get("consecutiveFailures", 0)) + 1
        backoff = FIRST_FAILURE_BACKOFF_SECONDS if failures == 1 else LATER_FAILURE_BACKOFF_SECONDS
        state["consecutiveFailures"] = failures
        state["nextCheckAt"] = ts + backoff
        state["lastAttemptAt"] = checked_iso
        _save_cache(resolved_cache, state)
        return {
            "status": "unavailable",
            "installedVersion": installed_version,
            "noticeRequired": False,
            "reason": "network-or-timeout",
        }

    state["consecutiveFailures"] = 0
    state["availableVersion"] = remote_version
    state["checkedAt"] = checked_iso
    state["nextCheckAt"] = ts + CHECK_TTL_SECONDS
    _save_cache(resolved_cache, state)

    remote_tuple = parse_semver(remote_version)
    if remote_tuple is not None and remote_tuple > installed_tuple:
        notice_required, reason, suppressed_until = _apply_preference(state, remote_version, ts)
        res = {
            "status": "update_available",
            "installedVersion": installed_version,
            "availableVersion": remote_version,
            "releasesUrl": releases_url,
            "source": "network",
            "checkedAt": checked_iso,
            "noticeRequired": notice_required,
        }
        if reason:
            res["reason"] = reason
        if suppressed_until:
            res["suppressedUntil"] = suppressed_until
        return res

    return {
        "status": "current",
        "installedVersion": installed_version,
        "availableVersion": remote_version,
        "source": "network",
        "checkedAt": checked_iso,
        "noticeRequired": False,
    }


def set_update_preference(
    mode: str,
    version: str,
    *,
    cache_path: Path | None = None,
    now: float | None = None,
) -> dict:
    if parse_semver(version) is None:
        raise ValueError(f"Invalid version '{version}': expected semantic version X.Y.Z")
    if mode not in ("snooze", "ignore"):
        raise ValueError(f"Unsupported preference mode: {mode}")

    resolved_cache = cache_path or default_cache_path()
    ts = time.time() if now is None else now
    state = _load_cache(resolved_cache)
    prefs = state.get("preferences")
    if not isinstance(prefs, dict):
        prefs = {}

    if mode == "snooze":
        until = ts + SNOOZE_SECONDS
        prefs[version] = {"mode": "snooze", "until": until}
        result = {"status": "snoozed", "version": version, "until": _iso_utc(until)}
    else:
        prefs[version] = {"mode": "ignore", "until": None}
        result = {"status": "ignored", "version": version}

    state["preferences"] = prefs
    _save_cache(resolved_cache, state)
    return result
