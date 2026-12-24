"""Application version & GitHub Releases OTA updater (download + SHA-256 verify + self-replace)."""
import hashlib
import hmac
import html
import json
import os
import re
import shlex
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

import certifi

from core.paths import app_data_dir

APP_VERSION = "1.1.3"
GITHUB_REPO = "mikemaz-dev/MiMute"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"

_CHUNK_SIZE = 64 * 1024


@dataclass
class UpdateInfo:
    latest_version: str
    release_url: str
    asset_url: Optional[str]
    asset_name: Optional[str]
    notes: str
    asset_size: int = 0
    checksums_url: Optional[str] = None
    install_mode: str = "source"  # "mac_app" | "mac_dmg" | "win_exe" | "win_download" | "source"


@dataclass
class DownloadResult:
    path: Path
    sha256: str
    verified_by_sums: bool


@dataclass
class ApplyResult:
    should_quit: bool
    message: str


def updates_dir() -> Path:
    d = app_data_dir() / "updates"
    d.mkdir(parents=True, exist_ok=True)
    return d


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


def _dir_is_writable(directory: Path) -> bool:
    try:
        probe = directory / f".mimute_write_probe_{os.getpid()}"
        probe.write_bytes(b"ok")
        probe.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def current_mac_app_bundle() -> Optional[Path]:
    """Return the enclosing .app bundle path when running frozen on macOS, else None."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix == ".app":
            return parent
    return None


def detect_install_mode() -> str:
    """Detect whether seamless in-place self-update is supported for this launch."""
    if not getattr(sys, "frozen", False):
        return "source"
    if sys.platform == "darwin":
        app = current_mac_app_bundle()
        if app is None:
            return "mac_dmg"
        app_str = str(app)
        # Never try to overwrite a mounted read-only DMG or Gatekeeper AppTranslocation path
        if app_str.startswith("/Volumes/") or "/AppTranslocation/" in app_str:
            return "mac_dmg"
        if _dir_is_writable(app.parent):
            return "mac_app"
        return "mac_dmg"
    if sys.platform == "win32":
        exe = Path(sys.executable).resolve()
        if _dir_is_writable(exe.parent):
            return "win_exe"
        return "win_download"
    return "source"


def _find_asset_by_suffix(assets: list, suffix: str) -> Tuple[Optional[str], Optional[str], int]:
    for a in assets:
        name = str(a.get("name", ""))
        url = a.get("browser_download_url")
        if name.lower().endswith(suffix) and url:
            return str(url), name, int(a.get("size") or 0)
    return None, None, 0


def _find_checksums_url(assets: list) -> Optional[str]:
    for a in assets:
        name = str(a.get("name", "")).lower()
        url = a.get("browser_download_url")
        if name == "sha256sums.txt" and url:
            return str(url)
    return None


def _pick_asset_for_platform(assets: list, mode: str) -> Tuple[Optional[str], Optional[str], int, str]:
    if sys.platform == "darwin":
        if mode == "mac_app":
            url, name, sz = _find_asset_by_suffix(assets, ".zip")
            if url:
                return url, name, sz, "mac_app"
            # Fall back to .dmg if release didn't attach .zip
            mode = "mac_dmg"
        url, name, sz = _find_asset_by_suffix(assets, ".dmg")
        return url, name, sz, mode
    if sys.platform == "win32":
        url, name, sz = _find_asset_by_suffix(assets, ".exe")
        return url, name, sz, mode
    return None, None, 0, mode


def _urlopen(url: str, timeout: float = 15.0):
    if url.startswith("file://"):
        return urllib.request.urlopen(url, timeout=timeout)
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json, application/octet-stream, */*",
            "User-Agent": f"MiMute/{APP_VERSION}",
        },
    )
    if url.startswith("https://"):
        ctx = ssl.create_default_context(cafile=certifi.where())
        return urllib.request.urlopen(req, timeout=timeout, context=ctx)
    return urllib.request.urlopen(req, timeout=timeout)


def fetch_latest_update(current_version: str = APP_VERSION, timeout: float = 6.0) -> Optional[UpdateInfo]:
    """Query GitHub Releases API (or local test manifest via MIMUTE_TEST_UPDATE_JSON)."""
    test_manifest = os.environ.get("MIMUTE_TEST_UPDATE_JSON", "").strip()
    if test_manifest and Path(test_manifest).is_file():
        data = json.loads(Path(test_manifest).read_text(encoding="utf-8"))
    else:
        with _urlopen(RELEASES_API, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

    tag = str(data.get("tag_name", "")).strip()
    if not tag or not is_newer_version(tag, current_version):
        return None

    clean_ver = tag.lstrip("vV")
    html_url = str(data.get("html_url") or RELEASES_PAGE)
    assets = data.get("assets") or []
    mode = detect_install_mode()
    asset_url, asset_name, asset_size, resolved_mode = _pick_asset_for_platform(assets, mode)
    checksums_url = _find_checksums_url(assets)
    notes = str(data.get("body") or "").strip()
    return UpdateInfo(
        latest_version=clean_ver,
        release_url=html_url,
        asset_url=asset_url,
        asset_name=asset_name,
        notes=notes,
        asset_size=asset_size,
        checksums_url=checksums_url,
        install_mode=resolved_mode,
    )


def parse_sha256sums(text: str) -> dict:
    """Parse standard sha256sum / shasum output into {basename: lowercase_hex}."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if m:
            digest = m.group(1).lower()
            fname = Path(m.group(2).strip()).name
            out[fname] = digest
    return out


def _inline_md_to_html(text: str) -> str:
    """Convert basic inline Markdown (**bold**, `code`, [label](url)) safely to styled HTML."""
    s = html.escape(text.strip())
    # Strip noisy GitHub auto-generated "by @user in https://..." suffix
    s = re.sub(r"\s+by\s+@[A-Za-z0-9_-]+\s+in\s+https?://\S+$", "", s)
    # Inline code `...`
    s = re.sub(
        r"`([^`]+)`",
        r"<span style='background-color:#1B1B25; color:#E9D5FF; font-family:Menlo,Consolas,monospace; font-size:11px;'>&nbsp;\1&nbsp;</span>",
        s,
    )
    # Bold **...**
    s = re.sub(r"\*\*([^*]+)\*\*", r"<span style='color:#FAFAFA; font-weight:600;'>\1</span>", s)
    # Markdown links [text](url)
    s = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        r"<a href='\2' style='color:#C084FC; text-decoration:none;'>\1</a>",
        s,
    )
    return s


def _classify_section(title: str) -> Tuple[str, str]:
    """Return (dot_color, pill_color) for a changelog heading."""
    low = title.lower()
    if any(k in low for k in ("fix", "bug", "исправ", "баг", "фикс", "p0")):
        return "#34D399", "#6EE7B7"
    if any(k in low for k in ("new", "feat", "add", "нов", "фич", "добав", "what's changed")):
        return "#C084FC", "#D8B4FE"
    if any(k in low for k in ("improv", "ui", "ux", "улучш", "интерфейс", "дизайн", "обнов")):
        return "#818CF8", "#A5B4FC"
    return "#A1A1AA", "#D4D4D8"


def extract_localized_notes(raw_md: str, lang: str = "ru") -> str:
    """If release notes include <!-- lang:ru --> / <!-- lang:en --> blocks, pick the active language."""
    text = (raw_md or "").strip()
    if not text:
        return ""
    lang_code = "en" if str(lang).lower().startswith("en") else "ru"
    m = re.search(
        rf"<!--\s*lang:{lang_code}\s*-->(.*?)<!--\s*/lang:{lang_code}\s*-->",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if m:
        return m.group(1).strip()
    # Fallback: strip any HTML comments if no matching language block exists
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL).strip()


def format_release_notes_html(raw_md: str, empty_fallback: str = "", lang: str = "ru") -> str:
    """Render GitHub release notes Markdown into clean, obsidian-themed HTML for QTextBrowser."""
    text = extract_localized_notes(raw_md, lang=lang)
    if not text:
        return (
            "<div style='color:#71717A; font-size:12.5px; line-height:1.55;'>"
            f"{html.escape(empty_fallback)}</div>"
        )

    blocks = []
    cur_bullets: list = []
    cur_dot = "#C084FC"

    def flush_bullets():
        nonlocal cur_bullets
        if not cur_bullets:
            return
        rows = []
        for item_html, dot_col in cur_bullets:
            rows.append(
                "<tr>"
                f"<td width='14' valign='top' style='padding:2px 6px 5px 0; color:{dot_col}; font-size:11px;'>•</td>"
                f"<td valign='top' style='padding:1px 0 5px 0; color:#D4D4D8; font-size:12.5px; line-height:1.48;'>{item_html}</td>"
                "</tr>"
            )
        blocks.append("<table cellspacing='0' cellpadding='0' width='100%' style='margin:2px 0 8px 0;'>" + "".join(rows) + "</table>")
        cur_bullets = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush_bullets()
            continue
        # Skip raw GitHub "Full Changelog: https://..." footer (we already have "View on GitHub")
        if re.match(r"^\*\*Full Changelog\*\*:", line, re.IGNORECASE):
            continue

        # Markdown heading (# / ## / ###)
        hm = re.match(r"^#{1,4}\s+(.+)$", line)
        if hm:
            flush_bullets()
            heading = hm.group(1).strip()
            dot_col, lbl_col = _classify_section(heading)
            cur_dot = dot_col
            top_pad = "10px" if blocks else "0px"
            blocks.append(
                f"<div style='margin:{top_pad} 0 5px 0; font-size:11px; font-weight:700; "
                f"letter-spacing:0.5px; color:{lbl_col};'>"
                f"<span style='color:{dot_col};'>●</span>&nbsp;&nbsp;{html.escape(heading.upper())}</div>"
            )
            continue

        # Bullet list (- / * / •)
        bm = re.match(r"^[-*•]\s+(.+)$", line)
        if bm:
            cur_bullets.append((_inline_md_to_html(bm.group(1)), cur_dot))
            continue

        # Plain paragraph
        flush_bullets()
        blocks.append(
            f"<div style='margin:0 0 6px 0; color:#A1A1AA; font-size:12.5px; line-height:1.5;'>"
            f"{_inline_md_to_html(line)}</div>"
        )

    flush_bullets()
    return "<div>" + "".join(blocks) + "</div>"


def download_and_verify_update(
    info: UpdateInfo,
    on_progress: Optional[Callable[[int, str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> DownloadResult:
    """Download the platform asset with live progress and strict SHA256SUMS.txt verification."""
    if not info.asset_url or not info.asset_name:
        raise RuntimeError("No downloadable binary found for this operating system.")

    prog = on_progress or (lambda *_: None)
    dest_dir = updates_dir()
    # Clean stale partial files
    safe_name = Path(info.asset_name).name
    part_path = dest_dir / f"{safe_name}.part"
    final_path = dest_dir / safe_name
    part_path.unlink(missing_ok=True)

    prog(2, f"Connecting ({safe_name})…")
    hasher = hashlib.sha256()
    downloaded = 0
    total = info.asset_size

    try:
        with _urlopen(info.asset_url, timeout=30.0) as resp, open(part_path, "wb") as out_f:
            cl = resp.headers.get("Content-Length") if hasattr(resp, "headers") and resp.headers else None
            if cl and cl.isdigit():
                total = int(cl)
            while True:
                if cancel_check and cancel_check():
                    raise InterruptedError("Cancelled by user.")
                chunk = resp.read(_CHUNK_SIZE)
                if not chunk:
                    break
                out_f.write(chunk)
                hasher.update(chunk)
                downloaded += len(chunk)
                if total > 0:
                    pct = min(90, max(3, int(downloaded * 88 / total) + 2))
                    prog(pct, f"{downloaded / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB")
                else:
                    prog(45, f"{downloaded / (1024 * 1024):.1f} MB")
    except Exception:
        part_path.unlink(missing_ok=True)
        raise

    actual_sha = hasher.hexdigest().lower()
    verified_by_sums = False

    if info.checksums_url:
        if cancel_check and cancel_check():
            part_path.unlink(missing_ok=True)
            raise InterruptedError("Cancelled by user.")
        prog(93, "Verifying SHA-256 checksum…")
        try:
            with _urlopen(info.checksums_url, timeout=15.0) as resp:
                sums_text = resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            part_path.unlink(missing_ok=True)
            raise RuntimeError(f"Could not download SHA256SUMS.txt: {exc}") from exc

        sums = parse_sha256sums(sums_text)
        expected = sums.get(safe_name)
        if not expected:
            part_path.unlink(missing_ok=True)
            raise RuntimeError(f"Checksum entry for '{safe_name}' missing in SHA256SUMS.txt.")
        if not hmac.compare_digest(actual_sha, expected):
            part_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"SHA-256 verification failed!\nExpected: {expected[:16]}…\nGot:      {actual_sha[:16]}…"
            )
        verified_by_sums = True

    if final_path.exists():
        final_path.unlink(missing_ok=True)
    part_path.replace(final_path)
    prog(98, "SHA-256 verified OK" if verified_by_sums else "Download complete")
    return DownloadResult(path=final_path, sha256=actual_sha, verified_by_sums=verified_by_sums)


def _clean_spawn_env() -> dict:
    """Return a copy of os.environ stripped of PyInstaller/Python variables for clean relaunch."""
    env = {}
    for k, v in os.environ.items():
        ku = k.upper()
        if (
            ku.startswith("_PYI_")
            or ku.startswith("_MEIPASS")
            or ku in ("PYTHONHOME", "PYTHONPATH", "TCL_LIBRARY", "TK_LIBRARY", "LD_LIBRARY_PATH", "MIMUTE_TEST_UPDATE_JSON")
            or ku.startswith("DYLD_")
        ):
            continue
        env[k] = v
    return env


def _apply_macos_app_zip(zip_path: Path) -> ApplyResult:
    target_app = current_mac_app_bundle()
    if target_app is None:
        raise RuntimeError("Cannot determine current .app bundle path.")

    stage_dir = Path(tempfile.mkdtemp(prefix="mimute_stage_", dir=str(updates_dir())))
    try:
        subprocess.run(
            ["ditto", "-xk", str(zip_path), str(stage_dir)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        apps = [p for p in stage_dir.glob("*.app") if p.is_dir()]
        if not apps:
            raise RuntimeError("Downloaded archive does not contain MiMute.app.")
        staged_app = apps[0]
        exe_inside = staged_app / "Contents" / "MacOS" / "MiMute"
        if not exe_inside.is_file():
            raise RuntimeError("Staged MiMute.app is missing its main executable.")

        # Verify bundle integrity if codesign is present
        if shutil.which("codesign"):
            chk = subprocess.run(
                ["codesign", "--verify", "--deep", "--strict", str(staged_app)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            if chk.returncode != 0:
                err = chk.stderr.decode("utf-8", "replace").strip()
                raise RuntimeError(f"New MiMute.app failed codesign verification: {err}")
    except Exception:
        shutil.rmtree(stage_dir, ignore_errors=True)
        raise

    pid = os.getpid()
    backup_app = target_app.parent / f".{target_app.name}.old_{pid}"
    script_path = updates_dir() / f"_apply_update_{pid}.sh"
    script = f"""#!/bin/sh
set -u
PID={pid}
TARGET={shlex.quote(str(target_app))}
STAGED={shlex.quote(str(staged_app))}
BACKUP={shlex.quote(str(backup_app))}
STAGE_DIR={shlex.quote(str(stage_dir))}
ZIP_FILE={shlex.quote(str(zip_path))}

i=0
while kill -0 "$PID" 2>/dev/null; do
    i=$((i + 1))
    if [ "$i" -ge 80 ]; then
        break
    fi
    sleep 0.25
done

rm -rf "$BACKUP"
if mv "$TARGET" "$BACKUP"; then
    if mv "$STAGED" "$TARGET" || ditto "$STAGED" "$TARGET"; then
        xattr -dr com.apple.quarantine "$TARGET" 2>/dev/null || true
        open -n "$TARGET"
        rm -rf "$BACKUP" "$STAGE_DIR" "$ZIP_FILE"
    else
        mv "$BACKUP" "$TARGET"
        rm -rf "$STAGE_DIR"
    fi
fi
rm -f "$0"
"""
    script_path.write_text(script, encoding="utf-8")
    os.chmod(script_path, 0o700)
    subprocess.Popen(
        ["/bin/sh", str(script_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=_clean_spawn_env(),
        start_new_session=True,
    )
    return ApplyResult(should_quit=True, message=f"Replacing {target_app.name} and relaunching…")


def _apply_windows_exe(new_exe: Path) -> ApplyResult:
    target_exe = Path(sys.executable).resolve()
    pid = os.getpid()
    old_exe = target_exe.with_name(f"{target_exe.name}.old")
    staged_exe = target_exe.with_name(f"{target_exe.name}.new")
    script_path = updates_dir() / f"_apply_update_{pid}.cmd"

    # Stage onto the same volume as target_exe so the final rename is atomic
    shutil.copy2(new_exe, staged_exe)

    # Escape percent signs for cmd.exe
    def _esc(p: Path) -> str:
        return str(p).replace("%", "%%")

    script = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "setlocal\r\n"
        f"set \"PID={pid}\"\r\n"
        f"set \"TARGET={_esc(target_exe)}\"\r\n"
        f"set \"STAGED={_esc(staged_exe)}\"\r\n"
        f"set \"NEWEXE={_esc(new_exe)}\"\r\n"
        f"set \"OLDEXE={_esc(old_exe)}\"\r\n"
        "set /a TRIES=0\r\n"
        ":waitpid\r\n"
        "tasklist /FI \"PID eq %PID%\" 2>nul | find \"%PID%\" >nul\r\n"
        "if not errorlevel 1 (\r\n"
        "  set /a TRIES+=1\r\n"
        "  if %TRIES% LSS 60 (\r\n"
        "    timeout /t 1 /nobreak >nul\r\n"
        "    goto waitpid\r\n"
        "  )\r\n"
        ")\r\n"
        "set /a SWAP=0\r\n"
        ":doswap\r\n"
        "if exist \"%OLDEXE%\" del /f /q \"%OLDEXE%\" >nul 2>&1\r\n"
        "move /Y \"%TARGET%\" \"%OLDEXE%\" >nul 2>&1\r\n"
        "if errorlevel 1 (\r\n"
        "  set /a SWAP+=1\r\n"
        "  if %SWAP% LSS 15 (\r\n"
        "    ping 127.0.0.1 -n 2 >nul\r\n"
        "    goto doswap\r\n"
        "  )\r\n"
        "  del /f /q \"%STAGED%\" >nul 2>&1\r\n"
        "  start \"\" \"%NEWEXE%\"\r\n"
        "  goto cleanup\r\n"
        ")\r\n"
        "move /Y \"%STAGED%\" \"%TARGET%\" >nul 2>&1\r\n"
        "if errorlevel 1 (\r\n"
        "  move /Y \"%OLDEXE%\" \"%TARGET%\" >nul 2>&1\r\n"
        "  del /f /q \"%STAGED%\" >nul 2>&1\r\n"
        "  start \"\" \"%NEWEXE%\"\r\n"
        "  goto cleanup\r\n"
        ")\r\n"
        "del /f /q \"%OLDEXE%\" \"%NEWEXE%\" >nul 2>&1\r\n"
        "start \"\" \"%TARGET%\"\r\n"
        ":cleanup\r\n"
        "(goto) 2>nul & del /f /q \"%~f0\"\r\n"
    )
    script_path.write_text(script, encoding="utf-8")
    creation_flags = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
    subprocess.Popen(
        ["cmd.exe", "/C", str(script_path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=_clean_spawn_env(),
        creationflags=creation_flags,
    )
    return ApplyResult(should_quit=True, message=f"Replacing {target_exe.name} and relaunching…")


def apply_downloaded_update(downloaded_path: Path, info: UpdateInfo) -> ApplyResult:
    """Install the verified update (seamless replace+relaunch when possible, else open file)."""
    mode = info.install_mode
    if mode == "mac_app" and downloaded_path.suffix.lower() == ".zip":
        return _apply_macos_app_zip(downloaded_path)
    if mode == "win_exe" and downloaded_path.suffix.lower() == ".exe":
        return _apply_windows_exe(downloaded_path)

    # Non-destructive fallback (DMG, read-only install dir, or running from source)
    if sys.platform == "darwin":
        if downloaded_path.suffix.lower() == ".dmg":
            subprocess.Popen(["open", str(downloaded_path)])
            return ApplyResult(should_quit=False, message=f"Opened {downloaded_path.name}")
        subprocess.Popen(["open", "-R", str(downloaded_path)])
        return ApplyResult(should_quit=False, message=f"Revealed {downloaded_path.name}")
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(downloaded_path)])
        return ApplyResult(should_quit=False, message=f"Revealed {downloaded_path.name}")
    return ApplyResult(should_quit=False, message=f"Saved to {downloaded_path}")
