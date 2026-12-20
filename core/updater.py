"""Application version & lightweight GitHub Releases update checker."""
import json
import re
import ssl
import sys
import urllib.request
from dataclasses import dataclass
from typing import Optional, Tuple

import certifi

APP_VERSION = "1.1.2"
GITHUB_REPO = "mikemaz-dev/MiMute"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"


@dataclass
class UpdateInfo:
    latest_version: str
    release_url: str
    asset_url: Optional[str]
    asset_name: Optional[str]
    notes: str


def parse_semver(tag: str) -> Tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", tag)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    a = parse_semver(latest)
    b = parse_semver(current)
    n = max(len(a), len(b))
    a += (0,) * (n - len(a))
    b += (0,) * (n - len(b))
    return a > b


def _pick_asset_for_platform(assets: list) -> Tuple[Optional[str], Optional[str]]:
    want_ext = ".dmg" if sys.platform == "darwin" else (".exe" if sys.platform == "win32" else "")
    if not want_ext:
        return None, None
    for a in assets:
        name = str(a.get("name", ""))
        url = a.get("browser_download_url")
        if name.lower().endswith(want_ext) and url:
            return str(url), name
    return None, None


def fetch_latest_update(current_version: str = APP_VERSION, timeout: float = 6.0) -> Optional[UpdateInfo]:
    """Query GitHub Releases API; return UpdateInfo if a newer release exists, else None."""
    req = urllib.request.Request(
        RELEASES_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"MiMute/{current_version}",
        },
    )
    ctx = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    tag = str(data.get("tag_name", "")).strip()
    if not tag or not is_newer_version(tag, current_version):
        return None

    clean_ver = tag.lstrip("vV")
    html_url = str(data.get("html_url") or RELEASES_PAGE)
    asset_url, asset_name = _pick_asset_for_platform(data.get("assets") or [])
    notes = str(data.get("body") or "").strip()
    return UpdateInfo(
        latest_version=clean_ver,
        release_url=html_url,
        asset_url=asset_url,
        asset_name=asset_name,
        notes=notes,
    )
