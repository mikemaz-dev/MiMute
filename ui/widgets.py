"""PurpleFlow × Raycast custom widgets & smooth animations."""
import math
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import (
    Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer,
    QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QColor, QDragEnterEvent, QDropEvent, QFont, QFontMetrics, QPainter,
    QPainterPath, QPen,
)
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QProgressBar,
    QPushButton, QSizePolicy, QSlider, QStackedWidget, QVBoxLayout, QWidget,
)

from assets.icons import render_icon, render_pixmap


class MiniDot(QWidget):
    """Tiny 6px jewel status dot (PurpleFlow footer/sidebar aesthetic)."""

    def __init__(self, color: str = "#3F3F46", pulsing: bool = False, parent=None):
        super().__init__(parent)
        self.setFixedSize(12, 12)
        self._color = QColor(color)
        self._pulsing = pulsing
        self._phase = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(2.0 * math.pi)
        self._anim.setDuration(2000)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)
        if pulsing:
            self._anim.start()

    def setColor(self, color: str, pulsing: bool = False):
        self._color = QColor(color)
        self._pulsing = pulsing
        if pulsing and self._anim.state() != QVariantAnimation.State.Running:
            self._anim.start()
        elif not pulsing:
            self._anim.stop()
        self.update()

    def _tick(self, v):
        self._phase = 0.5 + 0.5 * math.sin(float(v))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        cx, cy = self.width() / 2, self.height() / 2
        if self._pulsing:
            halo = QColor(self._color)
            halo.setAlpha(int(20 + 65 * self._phase))
            r = 3.2 + 2.2 * self._phase
            p.setBrush(halo)
            p.drawEllipse(QRectF(cx - r, cy - r, 2 * r, 2 * r))
        p.setBrush(self._color)
        p.drawEllipse(QRectF(cx - 2.8, cy - 2.8, 5.6, 5.6))
        p.end()


class IOSToggleSwitch(QWidget):
    """Minimal monochrome/emerald sliding toggle switch."""
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self._checked = checked
        self._pos = 1.0 if checked else 0.0
        self.setFixedSize(40, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._anim = QPropertyAnimation(self, b"thumbPos", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool, animate: bool = True):
        val = bool(val)
        if self._checked == val:
            return
        self._checked = val
        if animate:
            self._anim.stop()
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(1.0 if val else 0.0)
            self._anim.start()
        else:
            self._pos = 1.0 if val else 0.0
            self.update()
        self.toggled.emit(self._checked)

    def _get_pos(self) -> float: return self._pos
    def _set_pos(self, v: float): self._pos = v; self.update()
    thumbPos = Property(float, _get_pos, _set_pos)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.setChecked(not self._checked, animate=True)
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        off_c, on_c = QColor("#272730"), QColor("#34D399")
        r = int(off_c.red() + (on_c.red() - off_c.red()) * self._pos)
        g = int(off_c.green() + (on_c.green() - off_c.green()) * self._pos)
        b = int(off_c.blue() + (on_c.blue() - off_c.blue()) * self._pos)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(r, g, b, 255 if self.isEnabled() else 100))
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 11, 11)
        m = 2.5
        d = self.height() - 2 * m
        x = m + (self.width() - 2 * m - d) * self._pos
        p.setBrush(QColor("#FAFAFA"))
        p.drawEllipse(QRectF(x, m, d, d))
        p.end()


class ToggleRow(QWidget):
    toggled = Signal(bool)

    def __init__(self, text: str = "", checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        self.switch = IOSToggleSwitch(checked=checked)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setStyleSheet("color: #D4D4D8; font-size: 13px;")
        lay.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignTop)
        lay.addWidget(self.label, 1)
        self.switch.toggled.connect(self.toggled.emit)

    def setText(self, text: str): self.label.setText(text)
    def isChecked(self) -> bool: return self.switch.isChecked()
    def setChecked(self, v: bool, animate: bool = True): self.switch.setChecked(v, animate=animate)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.switch.setChecked(not self.switch.isChecked(), animate=True)
            e.accept()
            return
        super().mouseReleaseEvent(e)


class SidebarNavRow(QFrame):
    """Raycast/PurpleFlow ultra-clean monochrome sidebar row with shortcut hint and status dot."""
    clicked = Signal()

    def __init__(self, icon_name: str, title: str, shortcut: str = "", parent=None):
        super().__init__(parent)
        self._icon_name = icon_name
        self._active = False
        self._done = False
        self._locked = False
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(9)

        self._icon = QLabel()
        self._icon.setFixedSize(16, 16)
        self._title = QLabel(title)
        self._dot = MiniDot("#34D399")
        self._dot.setVisible(False)
        self._key = QLabel(shortcut)
        self._key.setStyleSheet("color: #52525B; font-size: 10.5px; font-family: 'Menlo', monospace; background: transparent;")

        lay.addWidget(self._icon)
        lay.addWidget(self._title, 1)
        lay.addWidget(self._dot)
        if shortcut:
            lay.addWidget(self._key)
        self._refresh()

    def setTitle(self, text: str):
        self._title.setText(text)

    def setState(self, *, active: Optional[bool] = None, done: Optional[bool] = None, locked: Optional[bool] = None):
        if active is not None: self._active = active
        if done is not None: self._done = done
        if locked is not None: self._locked = locked
        self.setCursor(Qt.CursorShape.ForbiddenCursor if self._locked else Qt.CursorShape.PointingHandCursor)
        self._refresh()

    def _refresh(self):
        if self._active:
            self.setStyleSheet(
                "SidebarNavRow { background: #1B1B22; border: 1px solid #282833; border-radius: 8px; }"
            )
        else:
            self.setStyleSheet(
                "SidebarNavRow { background: transparent; border: 1px solid transparent; border-radius: 8px; }"
                "SidebarNavRow:hover { background: #14141A; }"
            )

        if self._locked:
            self._icon.setPixmap(render_pixmap("lock", "#3F3F46", 14))
            self._title.setStyleSheet("font-size: 13px; font-weight: 500; color: #3F3F46; background: transparent;")
            self._dot.setVisible(False)
        else:
            ic_col = "#FAFAFA" if self._active else "#71717A"
            tx_col = "#FAFAFA" if self._active else "#A1A1AA"
            fw = "600" if self._active else "500"
            self._icon.setPixmap(render_pixmap(self._icon_name, ic_col, 15))
            self._title.setStyleSheet(f"font-size: 13px; font-weight: {fw}; color: {tx_col}; background: transparent;")
            self._dot.setVisible(self._done)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self._locked:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class PurpleFlowCard(QFrame):
    """Exact PurpleFlow-style vertical action card: icon tile top-left, subtle arrow top-right."""
    clicked = Signal()

    def __init__(self, icon_name: str, parent=None):
        super().__init__(parent)
        self._icon_name = icon_name
        self._locked = False
        self._hovered = False
        self.setMinimumHeight(182)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self._tile = QLabel()
        self._tile.setFixedSize(38, 38)
        self._tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._tile.setStyleSheet(
            "background: #1A1A21; border: 1px solid #272731; border-radius: 10px;"
        )
        self._arrow = QLabel()
        self._arrow.setFixedSize(18, 18)
        top.addWidget(self._tile)
        top.addStretch(1)
        top.addWidget(self._arrow, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)

        lay.addSpacing(10)
        self._title = QLabel()
        self._title.setStyleSheet("font-size: 15px; font-weight: 600; color: #F4F4F5; background: transparent;")
        self._desc = QLabel()
        self._desc.setWordWrap(True)
        self._desc.setStyleSheet("font-size: 12.5px; color: #71717A; background: transparent;")
        lay.addWidget(self._title)
        lay.addWidget(self._desc)
        lay.addStretch(1)
        self._refresh()

    def setCopy(self, title: str, desc: str):
        self._title.setText(title)
        self._desc.setText(desc)

    def setLocked(self, locked: bool, done: bool = False):
        self._locked = locked
        self._done = done
        self.setCursor(Qt.CursorShape.ForbiddenCursor if locked else Qt.CursorShape.PointingHandCursor)
        self._refresh()

    def _refresh(self):
        if self._locked:
            self.setStyleSheet("PurpleFlowCard { background: #0D0D10; border: 1px solid #18181E; border-radius: 14px; }")
            self._tile.setPixmap(render_pixmap("lock", "#3F3F46", 17))
            self._arrow.setPixmap(render_pixmap("arrow_right", "#272730", 15))
            self._title.setStyleSheet("font-size: 15px; font-weight: 600; color: #52525B; background: transparent;")
            self._desc.setStyleSheet("font-size: 12.5px; color: #3F3F46; background: transparent;")
        else:
            bg = "#15151B" if self._hovered else "#101014"
            bd = "#2F2F3B" if self._hovered else "#1E1E25"
            self.setStyleSheet(f"PurpleFlowCard {{ background: {bg}; border: 1px solid {bd}; border-radius: 14px; }}")
            ic_col = "#34D399" if getattr(self, "_done", False) else "#E4E4E7"
            self._tile.setPixmap(render_pixmap(self._icon_name, ic_col, 18))
            self._arrow.setPixmap(render_pixmap("arrow_right", "#E4E4E7" if self._hovered else "#52525B", 15))
            self._title.setStyleSheet("font-size: 15px; font-weight: 600; color: #F4F4F5; background: transparent;")
            self._desc.setStyleSheet("font-size: 12.5px; color: #71717A; background: transparent;")

    def enterEvent(self, e):
        self._hovered = True
        self._refresh()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hovered = False
        self._refresh()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self._locked:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class RaycastSoundRow(QFrame):
    """Raycast-style sleek list row for sound presets with circular play preview."""
    selected = Signal(str)
    preview_requested = Signal(str)

    def __init__(self, preset_id: str, index_key: str, has_preview: bool = True, parent=None):
        super().__init__(parent)
        self.preset_id = preset_id
        self._selected = False
        self._hovered = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 11, 12, 11)
        lay.setSpacing(12)

        self._dot = MiniDot("#3F3F46")
        lay.addWidget(self._dot)

        mid = QVBoxLayout()
        mid.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(8)
        self._name = QLabel()
        self._name.setStyleSheet("font-size: 13.5px; font-weight: 600; color: #F4F4F5; background: transparent;")
        self._badge = QLabel()
        self._badge.setStyleSheet(
            "background: #1B1B22; border: 1px solid #282834; color: #A1A1AA; "
            "border-radius: 5px; padding: 1px 7px; font-size: 11px; font-weight: 500;"
        )
        top.addWidget(self._name)
        top.addWidget(self._badge)
        top.addStretch(1)

        self._desc = QLabel()
        self._desc.setWordWrap(True)
        self._desc.setStyleSheet("font-size: 12px; color: #71717A; background: transparent;")
        mid.addLayout(top)
        mid.addWidget(self._desc)
        lay.addLayout(mid, 1)

        self._key = QLabel(index_key)
        self._key.setObjectName("Keycap")
        self._key.setFixedSize(24, 22)
        self._key.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._key)

        self.play_btn = QPushButton()
        self.play_btn.setFixedSize(30, 30)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.setIcon(render_icon("play", "#E4E4E7", 12))
        self.play_btn.setStyleSheet(
            "QPushButton { background: #1B1B22; border: 1px solid #2A2A35; border-radius: 15px; }"
            "QPushButton:hover { background: #2D2D3A; border-color: #525266; }"
        )
        self.play_btn.clicked.connect(lambda: self.preview_requested.emit(self.preset_id))
        if has_preview:
            lay.addWidget(self.play_btn)
        else:
            spacer = QWidget()
            spacer.setFixedSize(30, 30)
            lay.addWidget(spacer)
        self._refresh()

    def setCopy(self, name: str, badge: str, desc: str, accent: str = "neutral"):
        self._name.setText(name)
        self._badge.setText(badge)
        self._desc.setText(desc)
        if accent == "purple":
            self._badge.setStyleSheet(
                "background: rgba(168, 85, 247, 0.14); border: 1px solid rgba(168, 85, 247, 0.30); "
                "color: #D8B4FE; border-radius: 5px; padding: 1px 7px; font-size: 11px; font-weight: 500;"
            )
        elif accent == "green":
            self._badge.setStyleSheet(
                "background: rgba(52, 211, 153, 0.12); border: 1px solid rgba(52, 211, 153, 0.28); "
                "color: #6EE7B7; border-radius: 5px; padding: 1px 7px; font-size: 11px; font-weight: 500;"
            )
        else:
            self._badge.setStyleSheet(
                "background: #1B1B22; border: 1px solid #282834; color: #A1A1AA; "
                "border-radius: 5px; padding: 1px 7px; font-size: 11px; font-weight: 500;"
            )

    def setSelected(self, val: bool):
        self._selected = val
        self._refresh()

    def _refresh(self):
        if self._selected:
            self.setStyleSheet(
                "RaycastSoundRow { background: #1B1B23; border: 1px solid #2E2E3C; border-radius: 10px; }"
            )
            self._dot.setColor("#A855F7", pulsing=False)
        elif self._hovered:
            self.setStyleSheet(
                "RaycastSoundRow { background: #14141A; border: 1px solid transparent; border-radius: 10px; }"
            )
            self._dot.setColor("#52525B", pulsing=False)
        else:
            self.setStyleSheet(
                "RaycastSoundRow { background: transparent; border: 1px solid transparent; border-radius: 10px; }"
            )
            self._dot.setColor("#2E2E38", pulsing=False)

    def enterEvent(self, e):
        self._hovered = True
        self._refresh()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hovered = False
        self._refresh()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.preset_id)
        super().mouseReleaseEvent(e)


class SmoothStackedWidget(QStackedWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._anim: Optional[QPropertyAnimation] = None

    def setCurrentIndexSmooth(self, index: int):
        if index == self.currentIndex() or index < 0 or index >= self.count():
            return
        self.setCurrentIndex(index)
        w = self.currentWidget()
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        eff.setOpacity(0.0)
        anim = QPropertyAnimation(eff, b"opacity", self)
        anim.setDuration(170)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: w.setGraphicsEffect(None))
        self._anim = anim
        anim.start()


class AnimatedProgress(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(6)
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setStyleSheet("font-size: 12px; color: #A1A1AA; background: transparent;")
        self.bar = QProgressBar()
        self.bar.setObjectName("ModernProgress")
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        lay.addWidget(self.label)
        lay.addWidget(self.bar)
        self._anim = QPropertyAnimation(self.bar, b"value", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def setProgress(self, pct: int, text: str, error: bool = False):
        self.label.setText(text)
        col = "#FCA5A5" if error else "#A1A1AA"
        self.label.setStyleSheet(f"font-size: 12px; color: {col}; background: transparent;")
        self._anim.stop()
        self._anim.setStartValue(self.bar.value())
        self._anim.setEndValue(max(0, min(100, pct)))
        self._anim.start()


class SegmentedChipBar(QWidget):
    """Compact monochrome segmented option chips (Raycast-style)."""
    changed = Signal(object)
    clicked_value = Signal(object)

    def __init__(self, options: List[Tuple[object, str]], parent=None):
        super().__init__(parent)
        self._value = options[0][0] if options else None
        self._btns: List[Tuple[object, QPushButton]] = []
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for val, text in options:
            b = QPushButton(text)
            b.setObjectName("ChipBtn")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, v=val: self._on_btn_click(v))
            lay.addWidget(b)
            self._btns.append((val, b))
        self._refresh()

    def _on_btn_click(self, val):
        self.clicked_value.emit(val)
        self.setValue(val, emit=True)

    def value(self):
        return self._value

    def setLabels(self, labels: List[str]):
        for (_, b), txt in zip(self._btns, labels):
            b.setText(txt)

    def setValue(self, val, emit: bool = False):
        if self._value == val and emit:
            return
        self._value = val
        self._refresh()
        if emit:
            self.changed.emit(val)

    def _refresh(self):
        for val, b in self._btns:
            b.setProperty("active", val == self._value)
            b.style().unpolish(b)
            b.style().polish(b)


class SliderRow(QWidget):
    """Sleek slider with title, monospace pill readout, and optional quick preset chips."""
    valueChanged = Signal(int)

    def __init__(
        self,
        minimum: int,
        maximum: int,
        value: int,
        fmt: Callable[[int], str],
        chips: Optional[List[Tuple[int, str]]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._fmt = fmt
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(7)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.title = QLabel()
        self.title.setStyleSheet("font-size: 13px; font-weight: 500; color: #E4E4E7; background: transparent;")
        self.pill = QLabel()
        self.pill.setStyleSheet(
            "background: #17171E; border: 1px solid #262632; color: #FAFAFA; "
            "border-radius: 6px; padding: 2px 9px; font-family: 'Menlo', monospace; font-size: 11.5px;"
        )
        top.addWidget(self.title, 1)
        top.addWidget(self.pill)
        lay.addLayout(top)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("ModernSlider")
        self.slider.setRange(minimum, maximum)
        self.slider.setValue(value)
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slider.valueChanged.connect(self._on_changed)
        lay.addWidget(self.slider)

        self.chips_bar: Optional[SegmentedChipBar] = None
        self.bottom_row: Optional[QHBoxLayout] = None
        if chips:
            self.bottom_row = QHBoxLayout()
            self.bottom_row.setContentsMargins(0, 2, 0, 0)
            self.chips_bar = SegmentedChipBar(chips)
            self.chips_bar.changed.connect(lambda v: self.setValue(int(v), emit=True))
            self.bottom_row.addWidget(self.chips_bar)
            self.bottom_row.addStretch(1)
            lay.addLayout(self.bottom_row)

        self._sync_readout(value)

    def setTitle(self, text: str):
        self.title.setText(text)

    def setFormatter(self, fmt: Callable[[int], str]):
        self._fmt = fmt
        self._sync_readout(self.slider.value())

    def value(self) -> int:
        return self.slider.value()

    def setValue(self, v: int, emit: bool = False):
        if not emit:
            self.slider.blockSignals(True)
        self.slider.setValue(int(v))
        if not emit:
            self.slider.blockSignals(False)
        self._sync_readout(self.slider.value())
        if emit:
            self.valueChanged.emit(self.slider.value())

    def _on_changed(self, v: int):
        self._sync_readout(v)
        self.valueChanged.emit(v)

    def _sync_readout(self, v: int):
        self.pill.setText(self._fmt(v))
        if self.chips_bar:
            self.chips_bar.setValue(v, emit=False)


class AudioDropZone(QFrame):
    """Drag & drop (or click) zone for WAV / MP3 / M4A / AIFF audio files."""
    file_selected = Signal(Path)
    clicked = Signal()

    ALLOWED_EXT = {".wav", ".mp3", ".m4a", ".aiff", ".aif", ".flac", ".ogg"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._dragging = False
        self._loaded = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 13, 16, 13)
        lay.setSpacing(12)
        self._ico = QLabel()
        self._ico.setFixedSize(28, 28)
        self._ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._ico.setStyleSheet("background: #1A1A22; border: 1px solid #282834; border-radius: 7px;")
        self._lbl = QLabel()
        self._lbl.setWordWrap(True)
        self._lbl.setStyleSheet("font-size: 12.5px; color: #A1A1AA; background: transparent;")
        lay.addWidget(self._ico)
        lay.addWidget(self._lbl, 1)
        self._refresh()

    def setText(self, text: str, loaded: bool = False):
        self._loaded = loaded
        self._lbl.setText(text)
        self._refresh()

    def _refresh(self):
        if self._dragging:
            self.setStyleSheet(
                "AudioDropZone { background: rgba(168, 85, 247, 0.12); "
                "border: 1px dashed #A855F7; border-radius: 11px; }"
            )
            self._ico.setPixmap(render_pixmap("upload", "#D8B4FE", 15))
            self._lbl.setStyleSheet("font-size: 12.5px; color: #F4F4F5; background: transparent;")
        elif self._loaded:
            self.setStyleSheet(
                "AudioDropZone { background: rgba(52, 211, 153, 0.06); "
                "border: 1px dashed rgba(52, 211, 153, 0.35); border-radius: 11px; }"
            )
            self._ico.setPixmap(render_pixmap("music", "#6EE7B7", 15))
            self._lbl.setStyleSheet("font-size: 12.5px; color: #D1FAE5; background: transparent;")
        else:
            self.setStyleSheet(
                "AudioDropZone { background: #121218; border: 1px dashed #2A2A36; border-radius: 11px; }"
                "AudioDropZone:hover { background: #16161E; border-color: #3D3D4E; }"
            )
            self._ico.setPixmap(render_pixmap("upload", "#A1A1AA", 15))
            self._lbl.setStyleSheet("font-size: 12.5px; color: #A1A1AA; background: transparent;")

    def _extract_audio(self, urls) -> Optional[Path]:
        for u in urls:
            p = Path(u.toLocalFile())
            if p.is_file() and p.suffix.lower() in self.ALLOWED_EXT:
                return p
        return None

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls() and self._extract_audio(e.mimeData().urls()):
            self._dragging = True
            self._refresh()
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, _):
        self._dragging = False
        self._refresh()

    def dropEvent(self, e: QDropEvent):
        self._dragging = False
        self._refresh()
        p = self._extract_audio(e.mimeData().urls())
        if p:
            self.file_selected.emit(p)
            e.acceptProposedAction()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class EventModeRow(QFrame):
    """Per-event row: Event name (+ optional custom file pill) | [Silent | Soft | Custom] | play preview."""
    mode_changed = Signal(str)
    custom_pick_requested = Signal()
    file_dropped = Signal(Path)
    preview_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._dragging = False
        self._refresh_border()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 9, 2, 9)
        lay.setSpacing(10)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(3)
        self.label = QLabel()
        self.label.setStyleSheet("font-size: 13px; color: #E4E4E7; background: transparent; border: none;")
        self.file_btn = QPushButton()
        self.file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.file_btn.setStyleSheet(
            "QPushButton { background: rgba(168, 85, 247, 0.10); color: #D8B4FE; "
            "border: 1px solid rgba(168, 85, 247, 0.28); border-radius: 5px; "
            "padding: 1px 7px; font-size: 11px; text-align: left; }"
            "QPushButton:hover { background: rgba(168, 85, 247, 0.20); color: #FFFFFF; }"
        )
        self.file_btn.setVisible(False)
        self.file_btn.clicked.connect(self.custom_pick_requested.emit)
        left.addWidget(self.label)
        f_row = QHBoxLayout()
        f_row.setContentsMargins(0, 0, 0, 0)
        f_row.addWidget(self.file_btn)
        f_row.addStretch(1)
        left.addLayout(f_row)

        self.chips = SegmentedChipBar([("silent", "Silent"), ("soft", "Soft"), ("custom", "Custom…")])
        self.chips.clicked_value.connect(self._on_chip_clicked)
        self.chips.changed.connect(lambda v: self.mode_changed.emit(str(v)))

        self.play_btn = QPushButton()
        self.play_btn.setFixedSize(28, 28)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.setIcon(render_icon("play", "#E4E4E7", 11))
        self.play_btn.setStyleSheet(
            "QPushButton { background: #1A1A22; border: 1px solid #2A2A35; border-radius: 14px; }"
            "QPushButton:hover { background: #2D2D3A; border-color: #525266; }"
        )
        self.play_btn.clicked.connect(self.preview_requested.emit)

        lay.addLayout(left, 1)
        lay.addWidget(self.chips)
        lay.addWidget(self.play_btn)

    def _on_chip_clicked(self, val):
        if str(val) == "custom" and self.mode() == "custom":
            self.custom_pick_requested.emit()

    def _refresh_border(self):
        if self._dragging:
            self.setStyleSheet(
                "EventModeRow { background: rgba(168, 85, 247, 0.10); "
                "border: 1px dashed #A855F7; border-radius: 8px; }"
            )
        else:
            self.setStyleSheet("EventModeRow { background: transparent; border-bottom: 1px solid #18181F; }")

    def setCopy(self, label: str, silent_txt: str, soft_txt: str, custom_txt: str = "Custom…"):
        self.label.setText(label)
        self.chips.setLabels([silent_txt, soft_txt, custom_txt])

    def setCustomFile(self, filename: Optional[str], pick_hint: str = ""):
        if filename:
            short = filename if len(filename) <= 30 else filename[:27] + "…"
            self.file_btn.setText(f"♪ {short}")
            self.file_btn.setVisible(self.mode() == "custom")
        elif self.mode() == "custom" and pick_hint:
            self.file_btn.setText(pick_hint)
            self.file_btn.setVisible(True)
        else:
            self.file_btn.setVisible(False)

    def mode(self) -> str:
        return str(self.chips.value())

    def setMode(self, m: str):
        self.chips.setValue(m, emit=False)

    def _extract_audio(self, urls) -> Optional[Path]:
        for u in urls:
            p = Path(u.toLocalFile())
            if p.is_file() and p.suffix.lower() in AudioDropZone.ALLOWED_EXT:
                return p
        return None

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls() and self._extract_audio(e.mimeData().urls()):
            self._dragging = True
            self._refresh_border()
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, _):
        self._dragging = False
        self._refresh_border()

    def dropEvent(self, e: QDropEvent):
        self._dragging = False
        self._refresh_border()
        p = self._extract_audio(e.mimeData().urls())
        if p:
            self.file_dropped.emit(p)
            e.acceptProposedAction()


class ObsidianComboBox(QComboBox):
    """QComboBox with crisp anti-aliased vector chevron (works identically on macOS & Windows)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ModernCombo")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor("#A1A1AA"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        cx = self.width() - 14.0
        cy = self.height() / 2.0 + 0.5
        p.drawLine(int(cx - 3.5), int(cy - 1.5), int(cx), int(cy + 2.0))
        p.drawLine(int(cx), int(cy + 2.0), int(cx + 3.5), int(cy - 1.5))
        p.end()


class PassportTile(QFrame):
    """Compact key-value tile for Firmware Inspector passport grid."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(
            "PassportTile { background: #121218; border: 1px solid #1E1E26; border-radius: 10px; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(13, 10, 13, 10)
        lay.setSpacing(3)
        self.key_lbl = QLabel()
        self.key_lbl.setStyleSheet("font-size: 11px; color: #71717A; background: transparent;")
        self.val_lbl = QLabel("—")
        self.val_lbl.setWordWrap(True)
        self.val_lbl.setStyleSheet(
            "font-size: 13px; font-weight: 600; color: #F4F4F5; background: transparent;"
        )
        lay.addWidget(self.key_lbl)
        lay.addWidget(self.val_lbl)

    def setData(self, key: str, val: str, accent: str = "#F4F4F5"):
        self.key_lbl.setText(key)
        self.val_lbl.setText(val)
        self.val_lbl.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {accent}; background: transparent;")


class VersionBadge(QWidget):
    """Minimal obsidian version pill with a gentle pulsing dot when an update is available."""

    clicked = Signal()
    hover_changed = Signal(bool)

    def __init__(self, version_text: str, parent=None):
        super().__init__(parent)
        self._text = version_text
        self._has_update = False
        self._hovered = False
        self._phase = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        self._font = QFont("Menlo")
        self._font.setStyleHint(QFont.StyleHint.Monospace)
        self._font.setPixelSize(10)
        self._font.setWeight(QFont.Weight.DemiBold)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(2.0 * math.pi)
        self._anim.setDuration(2400)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_tick)

        self._update_metrics()

    def _on_tick(self, val):
        self._phase = float(val)
        self.update()

    def _update_metrics(self):
        fm = QFontMetrics(self._font)
        tw = fm.horizontalAdvance(self._text)
        extra = 12 if self._has_update else 0
        self.setFixedSize(tw + 14 + extra, 21)

    def setUpdateAvailable(self, available: bool):
        if self._has_update == available:
            return
        self._has_update = available
        self._update_metrics()
        if available:
            self._anim.start()
        else:
            self._anim.stop()
            self._phase = 0.0
        self.update()

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        self.hover_changed.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        self.hover_changed.emit(False)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)

        if self._has_update:
            bg = QColor(168, 85, 247, 56 if self._hovered else 36)
            border = QColor(216, 180, 254, 195 if self._hovered else 120)
            txt_col = QColor("#FFFFFF" if self._hovered else "#F3E8FF")
        else:
            bg = QColor("#22222C" if self._hovered else "#181820")
            border = QColor("#3F3F52" if self._hovered else "#272731")
            txt_col = QColor("#FAFAFA" if self._hovered else "#A1A1AA")

        p.setBrush(bg)
        p.setPen(QPen(border, 1.0))
        p.drawRoundedRect(r, 6.0, 6.0)

        text_left = 7.0
        if self._has_update:
            cx, cy = 10.0, self.height() / 2.0
            # Soft breathing halo
            pulse = 0.5 - 0.5 * math.cos(self._phase)  # 0 -> 1 -> 0 smoothly
            halo = QColor("#C084FC")
            halo.setAlphaF(0.42 * (1.0 - pulse))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            hr = 2.6 + 3.8 * pulse
            p.drawEllipse(QPointF(cx, cy), hr, hr)

            # Crisp jewel center dot
            p.setBrush(QColor("#D8B4FE" if self._hovered else "#C084FC"))
            p.drawEllipse(QPointF(cx, cy), 2.5, 2.5)
            text_left = 17.0

        p.setFont(self._font)
        p.setPen(txt_col)
        text_rect = QRectF(text_left, 0.0, self.width() - text_left - 5.0, float(self.height()))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignCenter, self._text)
        p.end()


class UpdateHintPopover(QWidget):
    """Floating obsidian popover anchored directly to the right of VersionBadge."""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._has_update = False
        self._arrow_y = 24.0
        self._hovered = False
        self._anchor: Optional[QWidget] = None

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setVisible(False)

        lay = QVBoxLayout(self)
        # Left margin reserves 7px for the left-pointing pointer arrow + 13px inner padding
        lay.setContentsMargins(20, 10, 14, 10)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(7)
        self._dot = MiniDot("#34D399", pulsing=False)
        self._title = QLabel()
        self._title.setStyleSheet(
            "font-size: 12px; font-weight: 600; color: #FAFAFA; background: transparent; border: none;"
        )
        self._pill = QLabel("NEW")
        self._pill.setStyleSheet(
            "background: rgba(168, 85, 247, 0.18); border: 1px solid rgba(192, 132, 252, 0.36); "
            "color: #E9D5FF; border-radius: 4px; padding: 0px 5px; font-size: 9px; font-weight: 700; "
            "letter-spacing: 0.4px;"
        )
        top.addWidget(self._dot)
        top.addWidget(self._title)
        top.addStretch(1)
        top.addWidget(self._pill)

        self._sub = QLabel()
        self._sub.setStyleSheet(
            "font-size: 11px; color: #A1A1AA; background: transparent; border: none; padding-left: 19px;"
        )

        lay.addLayout(top)
        lay.addWidget(self._sub)

        self._eff = QGraphicsOpacityEffect(self)
        self._eff.setOpacity(0.0)
        self.setGraphicsEffect(self._eff)
        self._fade = QPropertyAnimation(self._eff, b"opacity", self)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_fade_done)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._do_fade_out)

    def _on_fade_done(self):
        if self._eff.opacity() <= 0.01:
            self.setVisible(False)

    def setContent(self, title: str, subtitle: str, has_update: bool):
        self._has_update = has_update
        self._title.setText(title)
        self._sub.setText(subtitle)
        self._pill.setVisible(has_update)
        self._dot.setColor("#C084FC" if has_update else "#34D399")
        self.adjustSize()
        self.setFixedWidth(max(222, self.sizeHint().width() + 4))
        self.adjustSize()
        self.update()

    def reposition(self, anchor: Optional[QWidget] = None):
        if anchor is not None:
            self._anchor = anchor
        if self._anchor is None or self.parentWidget() is None:
            return
        parent = self.parentWidget()
        a_pos = self._anchor.mapTo(parent, QPointF(0, 0).toPoint())
        a_center_y = a_pos.y() + self._anchor.height() / 2.0
        x = min(a_pos.x() + self._anchor.width() + 6, parent.width() - self.width() - 14)
        y = max(10, min(int(a_center_y - self.height() / 2.0), parent.height() - self.height() - 10))
        self._arrow_y = max(14.0, min(self.height() - 14.0, a_center_y - y))
        self.move(x, y)
        self.update()

    def showAnchored(self, anchor: QWidget, auto_hide_ms: int = 0):
        self._hide_timer.stop()
        if anchor.parentWidget() and anchor.parentWidget().layout():
            anchor.parentWidget().layout().activate()
        self.reposition(anchor)
        self.raise_()
        if not self.isVisible():
            self._eff.setOpacity(0.0)
            self.setVisible(True)
        self._fade.stop()
        self._fade.setDuration(150)
        self._fade.setStartValue(self._eff.opacity())
        self._fade.setEndValue(1.0)
        self._fade.start()
        if auto_hide_ms > 0:
            self._hide_timer.start(auto_hide_ms)
        QTimer.singleShot(0, lambda: self.reposition(anchor))

    def scheduleHide(self, delay_ms: int = 220):
        if self._hovered:
            return
        self._hide_timer.start(delay_ms)

    def _do_fade_out(self):
        if self._hovered or not self.isVisible():
            return
        self._fade.stop()
        self._fade.setDuration(170)
        self._fade.setStartValue(self._eff.opacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def hideImmediately(self):
        self._hide_timer.stop()
        self._fade.stop()
        self._eff.setOpacity(0.0)
        self.setVisible(False)

    def enterEvent(self, event):
        self._hovered = True
        self._hide_timer.stop()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        self.scheduleHide(180)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.hideImmediately()
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        left_x = 7.0
        w = float(self.width())
        h = float(self.height())
        r = 10.0
        ay = self._arrow_y
        ah = 6.0

        path = QPainterPath()
        path.moveTo(left_x + r, 1.0)
        path.lineTo(w - r, 1.0)
        path.quadTo(w - 1.0, 1.0, w - 1.0, 1.0 + r)
        path.lineTo(w - 1.0, h - r - 1.0)
        path.quadTo(w - 1.0, h - 1.0, w - r, h - 1.0)
        path.lineTo(left_x + r, h - 1.0)
        path.quadTo(left_x, h - 1.0, left_x, h - r - 1.0)
        path.lineTo(left_x, ay + ah)
        path.lineTo(1.0, ay)
        path.lineTo(left_x, ay - ah)
        path.lineTo(left_x, 1.0 + r)
        path.quadTo(left_x, 1.0, left_x + r, 1.0)
        path.closeSubpath()

        bg = QColor("#16161F" if self._hovered else "#121218")
        if self._has_update:
            border = QColor(216, 180, 254, 150 if self._hovered else 95)
        else:
            border = QColor("#363646" if self._hovered else "#272733")

        p.fillPath(path, bg)
        p.setPen(QPen(border, 1.0))
        p.drawPath(path)
        p.end()
