#!/usr/bin/env python3
"""MiMute — macOS/Windows/Linux GUI firmware studio for Xiaomi Mi Portable BT Speaker 16W (MDZ-36-DB)."""
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.paths import bundle_root
from core.updater import APP_VERSION
from ui.main_window import MiMuteWindow


def _set_macos_app_name(name: str):
    """Ensure macOS menu bar shows 'MiMute' instead of 'Python' even when run from source."""
    if sys.platform != "darwin":
        return
    try:
        import ctypes
        import ctypes.util

        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/Foundation.framework/Foundation"
        )
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.sel_registerName.restype = ctypes.c_void_p
        msg = objc.objc_msgSend

        # NSBundle.mainBundle.infoDictionary["CFBundleName"] = name
        msg.restype = ctypes.c_void_p
        msg.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        ns_bundle = objc.objc_getClass(b"NSBundle")
        main_bundle = msg(ns_bundle, objc.sel_registerName(b"mainBundle"))
        info_dict = msg(main_bundle, objc.sel_registerName(b"infoDictionary"))
        if not info_dict:
            return

        ns_str_cls = objc.objc_getClass(b"NSString")
        msg.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
        sel_utf8 = objc.sel_registerName(b"stringWithUTF8String:")
        val = msg(ns_str_cls, sel_utf8, name.encode("utf-8"))
        for key in (b"CFBundleName", b"CFBundleDisplayName"):
            k = msg(ns_str_cls, sel_utf8, key)
            msg.restype = None
            msg.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            msg(info_dict, objc.sel_registerName(b"setObject:forKey:"), val, k)
            msg.restype = ctypes.c_void_p
            msg.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
    except Exception:
        pass


def main():
    _set_macos_app_name("MiMute")
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("MiMute")
    app.setApplicationDisplayName("MiMute")
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("mikemaz-dev")
    app.setOrganizationDomain("mikemaz-dev.github.io")
    app.setStyle("Fusion")

    icon_p = bundle_root() / "assets" / ("MiMute.icns" if sys.platform == "darwin" else "app_icon.svg")
    if icon_p.is_file():
        app.setWindowIcon(QIcon(str(icon_p)))

    win = MiMuteWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
