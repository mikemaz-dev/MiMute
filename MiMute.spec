# -*- mode: python ; coding: utf-8 -*-
"""Optimized cross-platform PyInstaller spec for MiMute (macOS .app + Windows .exe)."""
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH)
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

datas = [
    (str(ROOT / "assets"), "assets"),
]
binaries = []
hiddenimports = ["certifi", "lameenc", "miniaudio", "_miniaudio", "_cffi_backend", "cffi"]

# Always bundle CA certificates + built-in audio codecs (lameenc + miniaudio/cffi)
datas += collect_data_files("certifi")

if IS_MAC:
    dylib = ROOT / "native" / "libadfu_iokit.dylib"
    if not dylib.is_file():
        raise FileNotFoundError(f"Missing native bridge: {dylib} — run `make` first.")
    binaries.append((str(dylib), "native"))
elif IS_WIN:
    # Bake libusb-1.0.dll right inside MiMute.exe so Windows users only need WinUSB (Zadig)
    try:
        lp_datas, lp_bins, lp_hiddens = collect_all("libusb_package")
        datas += lp_datas
        binaries += lp_bins
        hiddenimports += lp_hiddens
    except Exception:
        pass
    hiddenimports += ["usb.backend.libusb1", "usb.core", "usb.util"]

# Strip heavy unused Qt & stdlib modules (~60% smaller, much faster startup)
EXCLUDES = [
    "tkinter", "unittest", "test", "pydoc", "doctest", "pdb",
    "PySide6.QtWebEngine", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
    "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQml", "PySide6.QtQmlModels",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtNetwork",
    "PySide6.QtNetworkAuth", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    "PySide6.QtPositioning", "PySide6.QtBluetooth", "PySide6.QtNfc",
    "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtPrintSupport",
    "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtStateMachine",
    "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtSpatialAudio",
    "PySide6.QtTextToSpeech", "PySide6.QtWebChannel", "PySide6.QtWebSockets",
]

a = Analysis(
    [str(ROOT / "mimute.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=2,
)

# Trim unneeded Qt image/translation plugins (keep all linked Qt frameworks intact for codesign)
def _keep_entry(entry):
    dest = entry[0].replace("\\", "/").lower()
    drop_substrings = (
        "imageformats/qgif", "imageformats/qwebp", "imageformats/qwbmp",
        "imageformats/qtiff", "imageformats/qjpeg",
        "translations/",
    )
    return not any(s in dest for s in drop_substrings)

a.binaries = [b for b in a.binaries if _keep_entry(b)]
a.datas = [d for d in a.datas if _keep_entry(d)]

pyz = PYZ(a.pure, a.zipped_data)

if IS_MAC:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="MiMute",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="MiMute",
    )
    app = BUNDLE(
        coll,
        name="MiMute.app",
        icon=str(ROOT / "assets" / "MiMute.icns"),
        bundle_identifier="dev.mikemaz.mimute",
        version="1.1.3",
        info_plist={
            "CFBundleName": "MiMute",
            "CFBundleDisplayName": "MiMute",
            "CFBundleExecutable": "MiMute",
            "CFBundleIdentifier": "dev.mikemaz.mimute",
            "CFBundleVersion": "1.1.3",
            "CFBundleShortVersionString": "1.1.3",
            "LSMinimumSystemVersion": "12.0",
            "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
            "NSHumanReadableCopyright": "MIT License © 2026 mikemaz-dev",
        },
    )
else:
    # Windows / Linux single-file portable executable
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="MiMute",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        icon=str(ROOT / "assets" / "MiMute.ico") if IS_WIN else None,
    )
