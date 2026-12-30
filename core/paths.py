"""Application paths (source tree + PyInstaller frozen bundle aware)."""
import os
import sys
from pathlib import Path


def bundle_root() -> Path:
    """Read-only resource root (works both from source and PyInstaller .app/.exe)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def app_data_dir() -> Path:
    """Persistent user-writable directory for SDK loaders, verified backups, and built images."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "MiMute"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", str(Path.home()))) / "MiMute"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "MiMute"
    base.mkdir(parents=True, exist_ok=True)
    return base


def loaders_dir() -> Path:
    d = app_data_dir() / "loaders"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backups_dir() -> Path:
    d = app_data_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def builds_dir() -> Path:
    d = app_data_dir() / "builds"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_dir() -> Path:
    """Temporary directory for preview WAVs and transient audio conversion files."""
    d = app_data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ui_prefs_path() -> Path:
    return app_data_dir() / "ui_prefs.json"


def presets_dir() -> Path:
    return bundle_root() / "assets" / "presets"


def native_iokit_dylib() -> Path:
    return bundle_root() / "native" / "libadfu_iokit.dylib"
