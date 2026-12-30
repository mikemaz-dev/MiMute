"""Ultra-crisp Lucide / SF-Symbols-inspired vector SVG icons rendered at 2x Retina."""
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_SVGS = {
    "home": (
        '<rect x="3" y="3" width="7" height="7" rx="1.8" stroke="{c}" stroke-width="1.65" fill="none"/>'
        '<rect x="14" y="3" width="7" height="7" rx="1.8" stroke="{c}" stroke-width="1.65" fill="none"/>'
        '<rect x="3" y="14" width="7" height="7" rx="1.8" stroke="{c}" stroke-width="1.65" fill="none"/>'
        '<rect x="14" y="14" width="7" height="7" rx="1.8" stroke="{c}" stroke-width="1.65" fill="none"/>'
    ),
    "speaker": (
        '<path d="M11 5L6 9H3a1 1 0 00-1 1v4a1 1 0 001 1h3l5 4V5z" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<path d="M15.5 8.5a5 5 0 010 7" stroke="{c}" stroke-width="1.65" stroke-linecap="round" fill="none"/>'
    ),
    "mute": (
        '<path d="M11 5L6 9H3a1 1 0 00-1 1v4a1 1 0 001 1h3l5 4V5z" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<path d="M21 9.5l-5 5m0-5l5 5" stroke="{c}" stroke-width="1.65" stroke-linecap="round"/>'
    ),
    "download": (
        '<path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v2a2 2 0 002 2h12a2 2 0 002-2v-2" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "shield": (
        '<path d="M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6l7-3z" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<path d="M9 12l2 2 4-4" stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "music": (
        '<path d="M9 18V6l11-2v12" stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<circle cx="6.5" cy="18" r="2.4" stroke="{c}" stroke-width="1.65" fill="none"/>'
        '<circle cx="17.5" cy="16" r="2.4" stroke="{c}" stroke-width="1.65" fill="none"/>'
    ),
    "bolt": (
        '<path d="M13 2.5L4.5 13.5H12L11 21.5l8.5-11H12L13 2.5z" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "recovery": (
        '<path d="M3.5 12a8.5 8.5 0 103-6.4L3.5 8.5m0-5v5h5" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "play": '<path d="M7.5 5.5v13l10.5-6.5L7.5 5.5z" fill="{c}"/>',
    "arrow_right": (
        '<path d="M5 12h14m0 0l-5-5m5 5l-5 5" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "check": (
        '<path d="M5 12.5l4.5 4.5L19 7.5" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "lock": (
        '<rect x="5" y="11" width="14" height="10" rx="2.5" stroke="{c}" stroke-width="1.65" fill="none"/>'
        '<path d="M8 11V7.5a4 4 0 018 0V11" stroke="{c}" stroke-width="1.65" stroke-linecap="round" fill="none"/>'
    ),
    "terminal": (
        '<rect x="3" y="4" width="18" height="16" rx="3" stroke="{c}" stroke-width="1.6" fill="none"/>'
        '<path d="M7 10l3 2.5L7 15m5 0h5" stroke="{c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "folder": (
        '<path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "usb": (
        '<path d="M12 3v14m0-14l-2.5 3h5L12 3zm0 11l4-3V9m-4 7l-4-3v-2" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<circle cx="12" cy="19.5" r="1.9" fill="{c}"/>'
        '<circle cx="16" cy="8.5" r="1.4" fill="{c}"/>'
        '<rect x="6.5" y="9" width="3" height="3" rx="0.6" fill="{c}"/>'
    ),
    "sliders": (
        '<path d="M4 6h16M4 12h16M4 18h16" stroke="{c}" stroke-width="1.6" stroke-linecap="round" fill="none"/>'
        '<circle cx="9" cy="6" r="2.2" fill="#0D0D10" stroke="{c}" stroke-width="1.65"/>'
        '<circle cx="15" cy="12" r="2.2" fill="#0D0D10" stroke="{c}" stroke-width="1.65"/>'
        '<circle cx="10" cy="18" r="2.2" fill="#0D0D10" stroke="{c}" stroke-width="1.65"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="6.8" stroke="{c}" stroke-width="1.65" fill="none"/>'
        '<path d="M20 20l-4.2-4.2" stroke="{c}" stroke-width="1.75" stroke-linecap="round"/>'
    ),
    "upload": (
        '<path d="M12 15V4m0 0l-4 4m4-4l4 4M4 16v2.5a2 2 0 002 2h12a2 2 0 002-2V16" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "bluetooth": (
        '<path d="M7 7.5l10 9-5 4.5V3l5 4.5-10 9" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "clock": (
        '<circle cx="12" cy="12" r="8.5" stroke="{c}" stroke-width="1.65" fill="none"/>'
        '<path d="M12 7.5V12l3.2 2" stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "volume": (
        '<path d="M11 5L6 9H3a1 1 0 00-1 1v4a1 1 0 001 1h3l5 4V5z" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
        '<path d="M15.5 8.5a5 5 0 010 7M18.5 5.8a9 9 0 010 12.4" '
        'stroke="{c}" stroke-width="1.6" stroke-linecap="round" fill="none"/>'
    ),
    "coffee": (
        '<path d="M17 8h1.5a3 3 0 010 6H17" stroke="{c}" stroke-width="1.65" stroke-linecap="round" fill="none"/>'
        '<path d="M4 8h13v6a5 5 0 01-5 5H9a5 5 0 01-5-5V8z" '
        'stroke="{c}" stroke-width="1.65" stroke-linejoin="round" fill="none"/>'
        '<path d="M8 3.5c0 1.2 1 1.2 1 2.4M12 3.5c0 1.2 1 1.2 1 2.4" '
        'stroke="{c}" stroke-width="1.5" stroke-linecap="round" fill="none"/>'
    ),
    "star": (
        '<path d="M12 3.2l2.65 5.36 5.92.86-4.28 4.18 1.01 5.9L12 16.72 6.7 19.5l1.01-5.9-4.28-4.18 5.92-.86L12 3.2z" '
        'stroke="{c}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "snowflake": (
        '<path d="M12 2.5v19M3.8 7.25l16.4 9.5M20.2 7.25l-16.4 9.5" '
        'stroke="{c}" stroke-width="1.55" stroke-linecap="round" fill="none"/>'
        '<path d="M9.8 4.8L12 6.8l2.2-2M9.8 19.2L12 17.2l2.2 2" '
        'stroke="{c}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "sparkles": (
        '<path d="M12 3l1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3z" '
        'stroke="{c}" stroke-width="1.6" stroke-linejoin="round" fill="none"/>'
        '<path d="M18.5 3.5v3M17 5h3M5.5 16.5v3M4 18h3" '
        'stroke="{c}" stroke-width="1.5" stroke-linecap="round" fill="none"/>'
    ),
    "equalizer": (
        '<path d="M4 18v-5M8 18V8M12 18v-8M16 18V5M20 18v-7" '
        'stroke="{c}" stroke-width="1.8" stroke-linecap="round" fill="none"/>'
    ),
    "chevron_down": (
        '<path d="M6 9l6 6 6-6" stroke="{c}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
    "chevron_right": (
        '<path d="M9 6l6 6-6 6" stroke="{c}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="none"/>'
    ),
}


def render_pixmap(name: str, color: str = "#E4E4E7", size: int = 18, dpr: float = 2.0) -> QPixmap:
    inner = _SVGS[name].format(c=color)
    xml = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{inner}</svg>'
    renderer = QSvgRenderer(QByteArray(xml.encode("utf-8")))
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    px.setDevicePixelRatio(dpr)
    return px


def render_icon(name: str, color: str = "#E4E4E7", size: int = 18) -> QIcon:
    return QIcon(render_pixmap(name, color=color, size=size))
