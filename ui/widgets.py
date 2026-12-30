"""PurpleFlow × Raycast custom widgets & smooth animations."""
import math
import random
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import (
    Property, QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRectF, Qt, QTimer,
    QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QColor, QDragEnterEvent, QDropEvent, QFont, QFontMetrics, QGuiApplication, QIcon, QLinearGradient,
    QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import (
    QComboBox, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit, QListView, QProgressBar,
    QPushButton, QSizePolicy, QSlider, QStackedWidget, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from assets.icons import render_icon, render_pixmap
from core.paths import bundle_root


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

    def setChecked(self, val: bool, animate: bool = True, emit: bool = True):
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
        if emit:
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
    def setChecked(self, v: bool, animate: bool = True, emit: bool = True):
        self.switch.setChecked(v, animate=animate, emit=emit)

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
        self.setMinimumHeight(152)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 15, 16, 15)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self._tile = QLabel()
        self._tile.setFixedSize(36, 36)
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

        lay.addSpacing(4)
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


class NoWheelSlider(QSlider):
    """QSlider that ignores mouse-wheel / trackpad scroll so scrolling a page never alters values."""

    def wheelEvent(self, event):
        event.ignore()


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

        self.slider = NoWheelSlider(Qt.Orientation.Horizontal)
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
    """QComboBox with crisp anti-aliased chevron and seamless rounded obsidian dropdown popup."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ModernCombo")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMaxVisibleItems(12)

        view = QListView(self)
        view.setObjectName("ObsidianPopupView")
        view.setUniformItemSizes(True)
        view.setMouseTracking(True)
        view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        view.setFrameShape(QFrame.Shape.NoFrame)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setItemDelegate(QStyledItemDelegate(view))
        self.setView(view)
        self._configure_popup_container()

    def _configure_popup_container(self):
        v = self.view()
        if v is None:
            return
        container = v.parentWidget()
        if container is None:
            return
        container.setObjectName("ObsidianPopupContainer")
        container.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        container.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        container.setAutoFillBackground(False)
        container.setStyleSheet("QWidget#ObsidianPopupContainer { background: transparent; border: none; }")
        if container.layout() is not None:
            container.layout().setContentsMargins(0, 0, 0, 0)
            container.layout().setSpacing(0)

    def _reposition_popup(self):
        v = self.view()
        if v is None:
            return
        container = v.parentWidget()
        if container is None or not container.isVisible():
            return
        fm = self.fontMetrics()
        max_txt = max((fm.horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        popup_w = max(self.width(), min(360, max_txt + 46))
        sh = v.sizeHintForRow(0)
        row_h = max(34, sh) if sh > 0 else 34
        visible_rows = min(max(1, self.count()), self.maxVisibleItems())
        popup_h = visible_rows * row_h + 14

        below = self.mapToGlobal(QPoint(0, self.height() + 4))
        above = self.mapToGlobal(QPoint(0, -popup_h - 4))
        scr = QGuiApplication.screenAt(below) or QGuiApplication.primaryScreen()
        x, y = below.x(), below.y()
        if scr is not None:
            avail = scr.availableGeometry()
            if y + popup_h > avail.bottom() - 8 and above.y() >= avail.top() + 8:
                y = above.y()
            if x + popup_w > avail.right() - 8:
                x = max(avail.left() + 8, avail.right() - popup_w - 8)
            x = max(avail.left() + 8, x)

        container.setGeometry(x, y, popup_w, popup_h)
        v.setGeometry(0, 0, popup_w, popup_h)

    def showPopup(self):
        self._configure_popup_container()
        super().showPopup()
        self._reposition_popup()
        QTimer.singleShot(0, self._reposition_popup)

    def wheelEvent(self, event):
        # Ignore wheel events while closed so scrolling the page never accidentally changes selection
        event.ignore()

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


class WinterOverlayWidget(QWidget):
    """Subtle click-through New Year garland + gentle snow overlay in obsidian monochrome palette."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._enabled = False
        self._phase = 0.0
        rng = random.Random(2026)
        # [x_norm, y_norm, radius, speed_y, sway_amp, phase, alpha]
        self._flakes = [
            [
                rng.random(),
                rng.random(),
                rng.uniform(1.1, 2.3),
                rng.uniform(0.00055, 0.0014),
                rng.uniform(4.0, 14.0),
                rng.uniform(0.0, math.tau),
                rng.randint(24, 72),
            ]
            for _ in range(26)
        ]
        self._timer = QTimer(self)
        self._timer.setInterval(36)
        self._timer.timeout.connect(self._tick)
        self.setVisible(False)

    def setFestiveEnabled(self, enabled: bool):
        self._enabled = bool(enabled)
        self.setVisible(self._enabled)
        if self._enabled:
            self.raise_()
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()

    def _tick(self):
        self._phase += 0.045
        for f in self._flakes:
            f[1] += f[3]
            if f[1] > 1.03:
                f[1] = -0.02
                f[0] = (f[0] + 0.37) % 1.0
        self.update()

    def paintEvent(self, _):
        if not self._enabled or self.width() < 100:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())

        # 1. Delicate top fairy-light micro-garland across the main workspace header
        x_start = 232.0 if w > 500.0 else 0.0
        span_w = max(120.0, w - x_start)
        # Soft obsidian fade behind garland so scrolled content never clashes with bulbs
        top_fade = QLinearGradient(0, 0, 0, 26)
        top_fade.setColorAt(0.0, QColor(9, 9, 11, 220))
        top_fade.setColorAt(0.6, QColor(9, 9, 11, 110))
        top_fade.setColorAt(1.0, QColor(9, 9, 11, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.fillRect(QRectF(x_start, 0.0, span_w, 26.0), top_fade)

        span_count = max(4, int(span_w // 175))
        seg_w = span_w / span_count
        wire_pen = QPen(QColor(255, 255, 255, 42), 1.0)
        p.setPen(wire_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        wire = QPainterPath()
        wire.moveTo(x_start, 1.5)
        bulbs: List[Tuple[float, float, int]] = []
        bulb_idx = 0
        for s in range(span_count):
            x0 = x_start + s * seg_w
            x1 = x_start + (s + 1) * seg_w
            xm = (x0 + x1) * 0.5
            sag = 11.5 if s % 2 == 0 else 8.5
            wire.quadTo(xm, sag, x1, 1.5)
            for t in (0.16, 0.38, 0.62, 0.84):
                mt = 1.0 - t
                bx = mt * mt * x0 + 2 * mt * t * xm + t * t * x1
                by = mt * mt * 1.5 + 2 * mt * t * sag + t * t * 1.5
                bulbs.append((bx, by + 1.8, bulb_idx))
                bulb_idx += 1
        p.drawPath(wire)

        palette = (
            QColor(245, 208, 138),  # warm champagne
            QColor(196, 181, 253),  # soft lavender
            QColor(224, 242, 254),  # frost white
        )
        p.setPen(Qt.PenStyle.NoPen)
        for bx, by, idx in bulbs:
            col = palette[idx % len(palette)]
            twinkle = 0.62 + 0.38 * math.sin(self._phase * 1.15 + idx * 0.85)
            halo_r = 8.0 + 2.5 * twinkle
            grad = QRadialGradient(QPointF(bx, by), halo_r)
            grad.setColorAt(0.0, QColor(col.red(), col.green(), col.blue(), int(115 * twinkle)))
            grad.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
            p.setBrush(grad)
            p.drawEllipse(QPointF(bx, by), halo_r, halo_r)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), int(225 * twinkle)))
            p.drawEllipse(QPointF(bx, by), 2.0, 2.0)

        # 2. Gentle drifting snow dust
        for x_n, y_n, r, _, amp, ph, alpha in self._flakes:
            fx = x_n * w + math.sin(self._phase * 0.6 + ph) * amp
            fy = y_n * h
            p.setBrush(QColor(235, 240, 255, alpha))
            p.drawEllipse(QPointF(fx, fy), r, r)
        p.end()


class EqCurvePreview(QWidget):
    """Minimal obsidian DSP frequency response visualizer (stock dashed vs. active lavender curve)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(112)
        self._stock_pts: List[Tuple[int, float]] = []
        self._edit_pts: List[Tuple[int, float]] = []

    def setCurves(self, stock_pts: List[Tuple[int, float]], edit_pts: List[Tuple[int, float]]):
        self._stock_pts = sorted(stock_pts, key=lambda x: x[0])
        self._edit_pts = sorted(edit_pts, key=lambda x: x[0])
        self.update()

    def _freq_to_x(self, hz: float, x0: float, cw: float) -> float:
        lo, hi = math.log10(30.0), math.log10(20000.0)
        v = max(30.0, min(20000.0, float(hz)))
        return x0 + ((math.log10(v) - lo) / (hi - lo)) * cw

    def _db_to_y(self, db: float, y0: float, ch: float) -> float:
        clamped = max(-18.0, min(18.0, float(db)))
        return y0 + ch * (0.5 - clamped / 36.0)

    def _smooth_path(self, pts: List[QPointF]) -> QPainterPath:
        path = QPainterPath()
        if not pts:
            return path
        path.moveTo(pts[0])
        for i in range(1, len(pts)):
            p0, p1 = pts[i - 1], pts[i]
            cx = (p0.x() + p1.x()) * 0.5
            path.cubicTo(QPointF(cx, p0.y()), QPointF(cx, p1.y()), p1)
        return path

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(QColor("#1F1F29"), 1.0))
        p.setBrush(QColor("#0C0C11"))
        p.drawRoundedRect(rect, 10, 10)

        x0, y0 = 32.0, 14.0
        cw = max(40.0, self.width() - 46.0)
        ch = max(40.0, self.height() - 34.0)

        # Horizontal dB grid (+12, 0, -12)
        font = QFont()
        font.setPointSize(8)
        p.setFont(font)
        for db, lbl in ((12, "+12"), (0, "0 dB"), (-12, "-12")):
            yy = self._db_to_y(db, y0, ch)
            p.setPen(QPen(QColor("#262634" if db == 0 else "#181822"), 1.0))
            p.drawLine(int(x0), int(yy), int(x0 + cw), int(yy))
            p.setPen(QColor("#52525B"))
            p.drawText(QRectF(2, yy - 7, 26, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, lbl)

        # Vertical frequency markers
        for hz, lbl in ((80, "80"), (200, "200"), (600, "600"), (2000, "2k"), (7000, "7k"), (16000, "16k")):
            xx = self._freq_to_x(hz, x0, cw)
            p.setPen(QPen(QColor("#161620"), 1.0))
            p.drawLine(int(xx), int(y0), int(xx), int(y0 + ch))
            p.setPen(QColor("#52525B"))
            p.drawText(QRectF(xx - 16, y0 + ch + 3, 32, 13), Qt.AlignmentFlag.AlignCenter, lbl)

        # Stock dashed reference curve
        if self._stock_pts:
            s_qpts = [QPointF(self._freq_to_x(hz, x0, cw), self._db_to_y(db, y0, ch)) for hz, db in self._stock_pts]
            sp = self._smooth_path(s_qpts)
            dash_pen = QPen(QColor("#52525B"), 1.2, Qt.PenStyle.DashLine)
            p.setPen(dash_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(sp)

        # Active edited curve + soft gradient fill
        if self._edit_pts:
            e_qpts = [QPointF(self._freq_to_x(hz, x0, cw), self._db_to_y(db, y0, ch)) for hz, db in self._edit_pts]
            ep = self._smooth_path(e_qpts)
            zero_y = self._db_to_y(0.0, y0, ch)
            fill_path = QPainterPath(ep)
            fill_path.lineTo(e_qpts[-1].x(), zero_y)
            fill_path.lineTo(e_qpts[0].x(), zero_y)
            fill_path.closeSubpath()
            grad = QLinearGradient(0, y0, 0, y0 + ch)
            grad.setColorAt(0.0, QColor(168, 85, 247, 52))
            grad.setColorAt(0.5, QColor(168, 85, 247, 16))
            grad.setColorAt(1.0, QColor(245, 208, 138, 28))
            p.fillPath(fill_path, grad)
            p.setPen(QPen(QColor("#C084FC"), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(ep)

            for pt in e_qpts:
                p.setPen(QPen(QColor("#09090B"), 1.5))
                p.setBrush(QColor("#E9D5FF"))
                p.drawEllipse(pt, 3.2, 3.2)
        p.end()


class VoiceSlotRow(QFrame):
    """Compact per-slot editor row for all 36 TTS_RC.LIB prompts (mode + custom file + preview + D&D)."""

    mode_changed = Signal(int, str)
    custom_pick_requested = Signal(int)
    file_dropped = Signal(int, Path)
    preview_requested = Signal(int)

    def __init__(self, slot: int, pid: int, parent=None):
        super().__init__(parent)
        self.slot = slot
        self.pid = pid
        self.setAcceptDrops(True)
        self._mode = "silent"
        self._drag_over = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(8)

        self.name_lbl = QLabel()
        self.name_lbl.setStyleSheet("font-size: 12.5px; color: #E4E4E7; background: transparent;")
        self.pid_lbl = QLabel(f"PID {pid}")
        self.pid_lbl.setStyleSheet(
            "font-family: 'Menlo', monospace; font-size: 10px; color: #52525B; background: transparent;"
        )

        self.combo = ObsidianComboBox()
        self.combo.setFixedWidth(158)
        self.combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.combo.currentIndexChanged.connect(self._on_combo_idx)

        self.file_btn = QPushButton()
        self.file_btn.setObjectName("GhostBtn")
        self.file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.file_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.file_btn.setMaximumWidth(124)
        self.file_btn.setStyleSheet(
            "QPushButton { background: #14141B; border: 1px solid #262632; border-radius: 6px; "
            "padding: 3px 8px; font-size: 11px; color: #C084FC; }"
            "QPushButton:hover { border-color: #A855F7; color: #E9D5FF; }"
        )
        self.file_btn.clicked.connect(lambda: self.custom_pick_requested.emit(self.slot))
        self.file_btn.setVisible(False)

        self.play_btn = QPushButton()
        self.play_btn.setFixedSize(26, 26)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.play_btn.setIcon(render_icon("play", "#A1A1AA", 11))
        self.play_btn.setStyleSheet(
            "QPushButton { background: #16161C; border: 1px solid #262630; border-radius: 13px; }"
            "QPushButton:hover { background: #262632; border-color: #3F3F52; }"
            "QPushButton:disabled { background: transparent; border-color: transparent; }"
        )
        self.play_btn.clicked.connect(lambda: self.preview_requested.emit(self.slot))

        lay.addWidget(self.name_lbl, 1)
        lay.addWidget(self.pid_lbl)
        lay.addWidget(self.file_btn)
        lay.addWidget(self.combo)
        lay.addWidget(self.play_btn)
        self._apply_style()

    def setCopy(self, label: str, mode_labels: Dict[str, str]):
        self.name_lbl.setText(label)
        self.combo.blockSignals(True)
        self.combo.clear()
        for key in ("silent", "quieter", "soft", "stock", "custom"):
            self.combo.addItem(mode_labels[key], key)
        self._select_combo_mode(self._mode)
        self.combo.blockSignals(False)

    def _select_combo_mode(self, mode: str):
        norm = "soft" if mode in ("soft_jbl", "warm_drop") else mode
        idx = self.combo.findData(norm)
        if idx >= 0:
            self.combo.setCurrentIndex(idx)

    def setMode(self, mode: str):
        self._mode = mode
        self.combo.blockSignals(True)
        self._select_combo_mode(mode)
        self.combo.blockSignals(False)
        self.file_btn.setVisible(mode == "custom")
        self.play_btn.setEnabled(mode != "silent")
        self.play_btn.setIcon(render_icon("play", "#A1A1AA" if mode != "silent" else "#27272E", 11))

    def setCustomFile(self, filename: Optional[str], pick_label: str):
        if filename:
            short = filename if len(filename) <= 15 else filename[:13] + "…"
            self.file_btn.setText(short)
            self.file_btn.setToolTip(filename)
        else:
            self.file_btn.setText(pick_label)
            self.file_btn.setToolTip("")

    def _on_combo_idx(self, idx: int):
        key = self.combo.itemData(idx)
        if key and key != self._mode:
            self._mode = key
            self.file_btn.setVisible(key == "custom")
            self.play_btn.setEnabled(key != "silent")
            self.play_btn.setIcon(render_icon("play", "#A1A1AA" if key != "silent" else "#27272E", 11))
            self.mode_changed.emit(self.slot, key)

    def _apply_style(self):
        if self._drag_over:
            self.setStyleSheet(
                "VoiceSlotRow { background: rgba(168,85,247,0.12); border: 1px dashed #A855F7; border-radius: 8px; }"
            )
        else:
            self.setStyleSheet(
                "VoiceSlotRow { background: #101015; border: 1px solid #1A1A22; border-radius: 8px; }"
                "VoiceSlotRow:hover { border-color: #272733; }"
            )

    def _extract_audio(self, e) -> Optional[Path]:
        if e.mimeData().hasUrls():
            for u in e.mimeData().urls():
                p = Path(u.toLocalFile())
                if p.is_file() and p.suffix.lower() in AudioDropZone.AUDIO_EXTS:
                    return p
        return None

    def dragEnterEvent(self, e: QDragEnterEvent):
        if self._extract_audio(e):
            self._drag_over = True
            self._apply_style()
            e.acceptProposedAction()

    def dragLeaveEvent(self, _):
        self._drag_over = False
        self._apply_style()

    def dropEvent(self, e: QDropEvent):
        self._drag_over = False
        self._apply_style()
        p = self._extract_audio(e)
        if p:
            self.file_dropped.emit(self.slot, p)
            e.acceptProposedAction()


class InWindowModalHost(QWidget):
    """Monolithic dimmed-scrim overlay inside the main window so every modal stays cohesive."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._sheet: Optional[QWidget] = None
        self._dismiss_on_scrim = True
        self._on_close: Optional[Callable[[], None]] = None
        self._closing = False
        self._scrim_alpha = 0.0

        self.setVisible(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(24, 24, 24, 24)
        self._lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._anim = QPropertyAnimation(self, b"scrimAlpha", self)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_anim_done)

    def _get_scrim_alpha(self) -> float:
        return self._scrim_alpha

    def _set_scrim_alpha(self, v: float):
        self._scrim_alpha = float(v)
        self.update()

    scrimAlpha = Property(float, _get_scrim_alpha, _set_scrim_alpha)

    def is_open(self) -> bool:
        return self.isVisible() and self._sheet is not None and not self._closing

    def current_sheet(self) -> Optional[QWidget]:
        return self._sheet

    def set_dismiss_on_scrim(self, allowed: bool):
        self._dismiss_on_scrim = bool(allowed)

    def present(
        self,
        sheet: QWidget,
        dismiss_on_scrim: bool = True,
        on_close: Optional[Callable[[], None]] = None,
    ):
        self._cleanup_sheet()
        self._sheet = sheet
        self._dismiss_on_scrim = dismiss_on_scrim
        self._on_close = on_close
        self._closing = False

        if self.parentWidget() is not None:
            self.setGeometry(self.parentWidget().rect())
        self._lay.addWidget(sheet, 0, Qt.AlignmentFlag.AlignCenter)
        sheet.show()
        self.setVisible(True)
        self.raise_()
        self.setFocus()

        self._anim.stop()
        self._anim.setDuration(180)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def dismiss(self):
        if not self.isVisible() or self._closing:
            return
        self._closing = True
        if self._sheet is not None:
            if hasattr(self._sheet, "stop_animations"):
                self._sheet.stop_animations()
            self._sheet.hide()
        self._anim.stop()
        self._anim.setDuration(130)
        self._anim.setStartValue(self._scrim_alpha)
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _cleanup_sheet(self):
        if self._sheet is not None:
            if hasattr(self._sheet, "stop_animations"):
                self._sheet.stop_animations()
            self._lay.removeWidget(self._sheet)
            self._sheet.setParent(None)
            self._sheet.deleteLater()
            self._sheet = None

    def _on_anim_done(self):
        if self._closing:
            cb = self._on_close
            self._on_close = None
            self._cleanup_sheet()
            self.setVisible(False)
            self._closing = False
            if cb is not None:
                cb()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(5, 5, 9, int(204 * self._scrim_alpha)))
        p.end()

    def mousePressEvent(self, event):
        if self._dismiss_on_scrim and self._sheet is not None:
            if not self._sheet.geometry().contains(event.position().toPoint()):
                self.dismiss()
                event.accept()
                return
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            if self._dismiss_on_scrim:
                self.dismiss()
            event.accept()
            return
        if self._sheet is not None and hasattr(self._sheet, "handle_modal_key"):
            if self._sheet.handle_modal_key(event):
                event.accept()
                return
        super().keyPressEvent(event)


class ObsidianStatusSheet(QFrame):
    """Monolithic in-window obsidian status/about sheet (replaces generic OS QMessageBox)."""

    closed = Signal()

    def __init__(
        self,
        headline: str,
        body: str,
        btn_text: str,
        pill_text: str = "",
        kind: str = "ok",
        rich_text: bool = False,
        app_icon_path: Optional[Path] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("ModalSheet")
        self.setFixedWidth(440 if kind == "about" else 400)
        self.setStyleSheet(
            "QFrame#ModalSheet { background: #101017; border: 1px solid #2A2A3B; border-radius: 18px; }"
            "QLabel { background: transparent; border: none; }"
            "QPushButton#PrimaryBtn { background: #F4F4F5; color: #09090B; border: none; "
            "border-radius: 9px; padding: 9px 22px; font-size: 13px; font-weight: 600; }"
            "QPushButton#PrimaryBtn:hover { background: #FFFFFF; }"
            "QPushButton#PrimaryBtn:pressed { background: #D4D4D8; }"
        )

        is_ok = (kind == "ok")
        is_about = (kind == "about")
        accent = "#C4B5FD" if is_about else ("#34D399" if is_ok else "#FBBF24")
        accent_bg = "rgba(168, 85, 247, 0.13)" if is_about else (
            "rgba(52, 211, 153, 0.12)" if is_ok else "rgba(251, 191, 36, 0.12)"
        )
        accent_bd = "rgba(196, 181, 253, 0.34)" if is_about else (
            "rgba(52, 211, 153, 0.34)" if is_ok else "rgba(251, 191, 36, 0.34)"
        )
        icon_name = "check" if is_ok else "alert"

        cl = QVBoxLayout(self)
        cl.setContentsMargins(26, 26, 26, 22)
        cl.setSpacing(10)

        if is_about and app_icon_path and app_icon_path.is_file():
            ico_wrap = QLabel()
            ico_wrap.setFixedSize(56, 56)
            ico_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ico_wrap.setPixmap(QIcon(str(app_icon_path)).pixmap(54, 54))
            cl.addWidget(ico_wrap, 0, Qt.AlignmentFlag.AlignHCenter)
        else:
            ico_wrap = QLabel()
            ico_wrap.setFixedSize(48, 48)
            ico_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ico_wrap.setStyleSheet(
                f"background: {accent_bg}; border: 1px solid {accent_bd}; border-radius: 24px;"
            )
            ico_wrap.setPixmap(render_pixmap(icon_name, accent, 22))
            cl.addWidget(ico_wrap, 0, Qt.AlignmentFlag.AlignHCenter)

        if pill_text:
            pill = QLabel(pill_text)
            pill.setStyleSheet(
                f"background: {accent_bg}; border: 1px solid {accent_bd}; color: {accent}; "
                "border-radius: 9px; padding: 3px 12px; font-family: 'Menlo', monospace; "
                "font-size: 10.5px; font-weight: 600;"
            )
            cl.addWidget(pill, 0, Qt.AlignmentFlag.AlignHCenter)

        h_lbl = QLabel(headline)
        h_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_lbl.setWordWrap(True)
        h_lbl.setStyleSheet("font-size: 17.5px; font-weight: 600; color: #FAFAFA; letter-spacing: -0.3px;")
        cl.addWidget(h_lbl)

        b_lbl = QLabel(body)
        if rich_text:
            b_lbl.setTextFormat(Qt.TextFormat.RichText)
            b_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft)
        else:
            b_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b_lbl.setWordWrap(True)
        b_lbl.setStyleSheet("font-size: 12.5px; color: #A1A1AA;")
        cl.addWidget(b_lbl)

        cl.addSpacing(8)
        btn = QPushButton(btn_text)
        btn.setObjectName("PrimaryBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.clicked.connect(self.closed.emit)
        cl.addWidget(btn)

    def handle_modal_key(self, event) -> bool:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.closed.emit()
            return True
        return False


class ObsidianInputSheet(QFrame):
    """Monolithic in-window obsidian text input modal (replaces generic QInputDialog)."""

    submitted = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        title: str,
        prompt: str,
        default_text: str,
        ok_text: str,
        cancel_text: str,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("ModalSheet")
        self.setFixedWidth(410)
        self.setStyleSheet(
            "QFrame#ModalSheet { background: #101017; border: 1px solid #2A2A3B; border-radius: 18px; }"
            "QLabel { background: transparent; border: none; }"
            "QPushButton#PrimaryBtn { background: #F4F4F5; color: #09090B; border: none; "
            "border-radius: 9px; padding: 8px 18px; font-size: 13px; font-weight: 600; }"
            "QPushButton#PrimaryBtn:hover { background: #FFFFFF; }"
            "QPushButton#SecondaryBtn { background: #16161D; color: #E4E4E7; border: 1px solid #272733; "
            "border-radius: 9px; padding: 8px 15px; font-size: 13px; font-weight: 500; }"
            "QPushButton#SecondaryBtn:hover { background: #1E1E28; }"
        )
        cl = QVBoxLayout(self)
        cl.setContentsMargins(24, 22, 24, 20)
        cl.setSpacing(10)

        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("font-size: 16.5px; font-weight: 600; color: #FAFAFA;")
        p_lbl = QLabel(prompt)
        p_lbl.setWordWrap(True)
        p_lbl.setStyleSheet("font-size: 12.5px; color: #A1A1AA;")

        self.inp = QLineEdit(default_text)
        self.inp.setObjectName("ModernInput")
        self.inp.selectAll()
        self.inp.returnPressed.connect(self._submit)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        btn_c = QPushButton(cancel_text)
        btn_c.setObjectName("SecondaryBtn")
        btn_c.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_c.clicked.connect(self.cancelled.emit)
        btn_ok = QPushButton(ok_text)
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(self._submit)
        row.addWidget(btn_c)
        row.addWidget(btn_ok)

        cl.addWidget(t_lbl)
        cl.addWidget(p_lbl)
        cl.addWidget(self.inp)
        cl.addSpacing(4)
        cl.addLayout(row)
        QTimer.singleShot(30, self.inp.setFocus)

    def _submit(self):
        txt = self.inp.text().strip()
        if txt:
            self.submitted.emit(txt)


class OnboardingVisualStage(QWidget):
    """Cinema-grade 60 FPS interactive motion stage with real MDZ-36-DB photo, parallax & crossfade."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(216)
        self.setMouseTracking(True)
        self._slide = 0
        self._prev_slide: Optional[int] = None
        self._blend = 1.0
        self._lang = "ru"
        self._t = 0.0
        self._last_ts = time.perf_counter()
        self._slide_t = 0.0
        self._mx = 0.0
        self._my = 0.0
        self._tx = 0.0
        self._ty = 0.0
        self._audio_pulse = 0.0

        sp_path = bundle_root() / "assets" / "speaker_mdz36db.png"
        self._speaker_px: Optional[QPixmap] = QPixmap(str(sp_path)) if sp_path.is_file() else None

        rng = random.Random(202612)
        self._stars = [
            (rng.random(), rng.random(), rng.uniform(0.7, 2.0), rng.uniform(0.3, 1.0), rng.uniform(0.0, math.tau), rng.randint(22, 72))
            for _ in range(34)
        ]
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def setLang(self, lang: str):
        self._lang = lang
        self.update()

    def triggerAudioPulse(self):
        self._audio_pulse = 1.0

    def start(self):
        self._last_ts = time.perf_counter()
        if not self._timer.isActive():
            self._timer.start()

    def stop(self):
        self._timer.stop()

    def setSlide(self, idx: int):
        if idx != self._slide:
            self._prev_slide = self._slide
            self._slide = idx
            self._blend = 0.0
            self._slide_t = 0.0
        self.update()

    def mouseMoveEvent(self, event):
        if self.width() > 0 and self.height() > 0:
            self._tx = max(-1.0, min(1.0, (event.position().x() / self.width()) * 2.0 - 1.0))
            self._ty = max(-1.0, min(1.0, (event.position().y() / self.height()) * 2.0 - 1.0))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._tx = 0.0
        self._ty = 0.0
        super().leaveEvent(event)

    def _tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_ts))
        self._last_ts = now
        # Frame-rate independent smooth clock
        self._t += dt * 1.45
        self._slide_t = min(1.0, self._slide_t + dt * 2.6)
        if self._blend < 1.0:
            self._blend = min(1.0, self._blend + dt * 3.8)
            if self._blend >= 1.0:
                self._prev_slide = None
        # Velvety critically-damped lerp for ambient parallax
        k = 1.0 - math.exp(-dt * 4.5)
        self._mx += (self._tx - self._mx) * k
        self._my += (self._ty - self._my) * k
        if self._audio_pulse > 0.0:
            self._audio_pulse = max(0.0, self._audio_pulse - dt * 1.4)
        self.update()

    def _scene_color(self, idx: int) -> QColor:
        cols = (
            QColor(52, 211, 153),   # 0: emerald studio safety
            QColor(168, 85, 247),   # 1: violet-champagne audio
            QColor(245, 208, 138),  # 2: warm gold DSP EQ
            QColor(125, 211, 252),  # 3: arctic aurora holiday
        )
        return cols[idx % 4]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)

        # Clip everything cleanly inside rounded cinema viewport
        clip = QPainterPath()
        clip.addRoundedRect(rect, 14, 14)
        p.setClipPath(clip)

        # Deep obsidian studio backdrop
        base = QLinearGradient(0, 0, 0, h)
        base.setColorAt(0.0, QColor("#0B0B11"))
        base.setColorAt(1.0, QColor("#08080C"))
        p.fillRect(rect, base)

        # Smoothly interpolated dual-aurora ambient glow reacting to mouse parallax
        c_now = self._scene_color(self._slide)
        if self._prev_slide is not None and self._blend < 1.0:
            c_old = self._scene_color(self._prev_slide)
            t = self._blend
            sc = QColor(
                int(c_old.red() * (1 - t) + c_now.red() * t),
                int(c_old.green() * (1 - t) + c_now.green() * t),
                int(c_old.blue() * (1 - t) + c_now.blue() * t),
            )
        else:
            sc = c_now

        px_shift = self._mx * 8.0
        py_shift = self._my * 5.0

        orb1 = QRadialGradient(QPointF(w * 0.5 + px_shift, h * 0.44 + py_shift), w * 0.48)
        orb1.setColorAt(0.0, QColor(sc.red(), sc.green(), sc.blue(), 64))
        orb1.setColorAt(0.45, QColor(sc.red(), sc.green(), sc.blue(), 20))
        orb1.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(rect, orb1)

        # Subtle perspective horizon grid (shifts gently with parallax)
        p.setPen(QPen(QColor(255, 255, 255, 10), 1.0))
        horizon_y = h * 0.72 + py_shift * 0.25
        for i in range(-6, 7):
            x_top = w * 0.5 + i * 36.0 + px_shift * 0.35
            x_bot = w * 0.5 + i * 92.0 + px_shift * 0.9
            p.drawLine(QPointF(x_top, horizon_y), QPointF(x_bot, h + 10))
        for k in range(4):
            gy = horizon_y + (k ** 1.45) * 14.0
            if gy < h:
                p.setPen(QPen(QColor(255, 255, 255, max(5, 14 - k * 2)), 1.0))
                p.drawLine(QPointF(0, gy), QPointF(w, gy))

        # Depth-layered drifting stardust / bokeh motes
        p.setPen(Qt.PenStyle.NoPen)
        for sx, sy, rad, dep, ph, al in self._stars:
            fx = (sx * w + math.sin(self._t * 0.45 + ph) * 10.0 * dep - px_shift * dep * 0.55) % w
            fy = (sy * h - self._t * (4.0 * dep) - py_shift * dep * 0.4) % h
            tw = 0.55 + 0.45 * math.sin(self._t * 1.4 + ph)
            p.setBrush(QColor(235, 240, 255, int(al * tw)))
            p.drawEllipse(QPointF(fx, fy), rad, rad)

        # Draw outgoing scene fading out + incoming scene fading in smoothly
        ease_in = 1.0 - (1.0 - self._slide_t) ** 3
        if self._prev_slide is not None and self._blend < 1.0:
            p.save()
            p.setOpacity(max(0.0, 1.0 - self._blend))
            self._draw_scene(p, self._prev_slide, w, h, 1.0, px_shift, py_shift)
            p.restore()

            p.save()
            p.setOpacity(min(1.0, self._blend))
            self._draw_scene(p, self._slide, w, h, ease_in, px_shift, py_shift)
            p.restore()
        else:
            self._draw_scene(p, self._slide, w, h, ease_in, px_shift, py_shift)

        # Crisp inner specular frame border
        p.setClipping(False)
        border_grad = QLinearGradient(0, 0, w, h)
        border_grad.setColorAt(0.0, QColor(sc.red(), sc.green(), sc.blue(), 85))
        border_grad.setColorAt(0.5, QColor(255, 255, 255, 28))
        border_grad.setColorAt(1.0, QColor(sc.red(), sc.green(), sc.blue(), 55))
        p.setPen(QPen(border_grad, 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 14, 14)
        p.end()

    def _draw_scene(self, p: QPainter, idx: int, w: float, h: float, ease: float, px: float, py: float):
        cx, cy = w * 0.5, h * 0.50
        if idx == 0:
            self._draw_slide_safety(p, w, h, cx, cy, ease, px, py)
        elif idx == 1:
            self._draw_slide_audio(p, w, h, cx, cy, ease, px, py)
        elif idx == 2:
            self._draw_slide_eq(p, w, h, cx, cy, ease, px, py)
        else:
            self._draw_slide_holiday(p, w, h, cx, cy, ease, px, py)

    def _draw_hud_pill(self, p: QPainter, x: float, y: float, w: float, h: float, text: str, col: str, border_col: str):
        r = QRectF(x, y, w, h)
        p.setPen(QPen(QColor(border_col), 1.0))
        p.setBrush(QColor(14, 14, 21, 228))
        p.drawRoundedRect(r, h * 0.5, h * 0.5)
        f = QFont("Menlo", 8)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(col))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_slide_safety(self, p: QPainter, w: float, h: float, cx: float, cy: float, ease: float, px: float, py: float):
        # Slow expanding sonar verification rings behind speaker
        for k in range(3):
            ph = (self._t * 0.20 + k * 0.333) % 1.0
            rad = (54.0 + ph * 92.0) * ease
            al = int((1.0 - ph) * 72)
            p.setPen(QPen(QColor(52, 211, 153, al), 1.15))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx + px * 0.25, cy + 4 + py * 0.2), rad, rad * 0.54)

        bob = math.sin(self._t * 0.72) * 2.2
        # Soft studio ground shadow
        sh_grad = QRadialGradient(QPointF(cx + px * 0.2, cy + 54), 125.0)
        sh_grad.setColorAt(0.0, QColor(0, 0, 0, 150))
        sh_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sh_grad)
        p.drawEllipse(QPointF(cx + px * 0.2, cy + 54), 124.0, 15.0)

        # Real Xiaomi MDZ-36-DB speaker PNG with studio rim backlight
        if self._speaker_px is not None and not self._speaker_px.isNull():
            sw = 296.0 * (0.94 + 0.06 * ease)
            sh = sw * (self._speaker_px.height() / max(1.0, float(self._speaker_px.width())))
            sx = cx - sw * 0.46 + px * 0.35
            sy = cy - sh * 0.50 + bob + py * 0.25

            rim = QRadialGradient(QPointF(cx + px * 0.3, cy + bob), sw * 0.48)
            rim.setColorAt(0.0, QColor(52, 211, 153, 44))
            rim.setColorAt(0.6, QColor(147, 197, 253, 16))
            rim.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(rim)
            p.drawEllipse(QPointF(cx + px * 0.3, cy + bob), sw * 0.48, sh * 0.85)

            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawPixmap(QRectF(sx, sy, sw, sh), self._speaker_px, QRectF(self._speaker_px.rect()))
            scan_left, scan_w = sx + 14.0, sw * 0.70
            scan_top, scan_h = sy + 6.0, sh - 12.0
        else:
            sx, sy, sw, sh = cx - 84 + px * 0.35, cy - 30 + bob + py * 0.25, 168.0, 62.0
            p.setPen(QPen(QColor(255, 255, 255, 42), 1.2))
            p.setBrush(QColor("#16161E"))
            p.drawRoundedRect(QRectF(sx, sy, sw, sh), 22, 22)
            scan_left, scan_w, scan_top, scan_h = sx + 10.0, sw - 20.0, sy, sh

        # Slow silky holographic emerald SHA-256 verification laser sweep
        scan_u = 0.5 + 0.5 * math.sin(self._t * 0.78)
        scan_x = scan_left + scan_u * scan_w
        beam = QLinearGradient(scan_x - 20, 0, scan_x + 20, 0)
        beam.setColorAt(0.0, QColor(52, 211, 153, 0))
        beam.setColorAt(0.5, QColor(110, 231, 183, 88))
        beam.setColorAt(1.0, QColor(52, 211, 153, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.fillRect(QRectF(scan_x - 20, scan_top - 4, 40, scan_h + 8), beam)
        p.setPen(QPen(QColor(110, 231, 183, 195), 1.4))
        p.drawLine(QPointF(scan_x, scan_top - 6), QPointF(scan_x, scan_top + scan_h + 6))

        # Crisp grounded HUD pills (integer-aligned, zero sub-pixel text jitter)
        p1_txt = "PASS 1/2 + 2/2 ✓" if self._lang == "en" else "2 ПРОХОДА • SHA-256 ✓"
        p2_txt = "VRAM LOCKED" if self._lang == "en" else "VRAM ЗАЩИЩЁН"
        p3_txt = "MDZ-36-DB • USB-C" if self._lang == "en" else "MDZ-36-DB • USB-C БЕЗ РАЗБОРКИ"
        p3_w = 158 if self._lang == "en" else 224
        self._draw_hud_pill(p, 18.0, 16.0, 160, 24, p1_txt, "#6EE7B7", "#234E3F")
        self._draw_hud_pill(p, w - 154.0, 16.0, 136, 24, p2_txt, "#C4B5FD", "#3C2D5C")
        self._draw_hud_pill(p, round(cx - p3_w * 0.5), h - 34.0, p3_w, 24, p3_txt, "#D4D4D8", "#2B2B3A")

    def _draw_slide_audio(self, p: QPainter, w: float, h: float, cx: float, cy: float, ease: float, px: float, py: float):
        pulse_boost = 1.0 + self._audio_pulse * 0.65
        pill_txt = "36 SLOTS • -21 dB" if self._lang == "en" else "36 СЛОТОВ • -21 dB"
        self._draw_hud_pill(p, round(cx - 82), 16.0, 164, 24, pill_txt, "#E9D5FF", "#553B7D")

        # Dual glowing acoustic wave ribbons behind the bars
        for layer, (amp, freq, spd, col) in enumerate((
            (20.0, 0.022, 1.35, QColor(245, 208, 138, 68)),
            (16.0, 0.030, -1.05, QColor(192, 132, 252, 92)),
        )):
            path = QPainterPath()
            for x_i in range(0, int(w) + 12, 10):
                u = min(1.0, max(0.0, x_i / max(1.0, w)))
                env = max(0.0, math.sin(u * math.pi)) ** 1.4
                yy = cy + 6 + math.sin(x_i * freq + self._t * spd + layer) * amp * env * ease * pulse_boost
                if x_i == 0:
                    path.moveTo(x_i, yy)
                else:
                    path.lineTo(x_i, yy)
            p.setPen(QPen(col, 1.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

        # 35 mirrored harmonic spectrum bars (warm champagne -> vivid lavender)
        n_bars = 35
        bar_w = 4.5
        gap = 5.0
        total_w = n_bars * bar_w + (n_bars - 1) * gap
        x0 = cx - total_w * 0.5
        for i in range(n_bars):
            u = i / (n_bars - 1)
            env = math.sin(u * math.pi) ** 0.85
            w1 = math.sin(self._t * 2.0 + i * 0.45)
            w2 = math.cos(self._t * 1.25 - i * 0.27)
            ripple = math.sin(abs(u - 0.5) * 14.0 - self._t * 6.0) * self._audio_pulse * 20.0
            bh = (8.0 + (32.0 + 26.0 * (0.5 + 0.5 * w1) * (0.55 + 0.45 * w2)) * env * pulse_boost + abs(ripple) * env) * ease
            bx = x0 + i * (bar_w + gap)
            by = cy + 6 - bh * 0.5
            r = int(245 * (1 - u) + 168 * u)
            g = int(208 * (1 - u) + 85 * u)
            b = int(138 * (1 - u) + 247 * u)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(r, g, b, 225))
            p.drawRoundedRect(QRectF(bx, by, bar_w, bh), 2.2, 2.2)

        # Calm grounded mini theme pills (zero jitter)
        themes_ru = (("Супер-прыжок", "#F5D08A"), ("Кристальная пещера", "#7DD3FC"), ("Спокойный диктор", "#C4B5FD"), ("Сектор 17", "#6EE7B7"))
        themes_en = (("Super Platformer", "#F5D08A"), ("Crystal Cavern", "#7DD3FC"), ("Calm Narrator", "#C4B5FD"), ("Sector 17", "#6EE7B7"))
        tlist = themes_ru if self._lang == "ru" else themes_en
        coords = [
            (20.0, 52.0, 144),
            (w - 186.0, 52.0, 166),
            (24.0, h - 42.0, 154),
            (w - 152.0, h - 42.0, 130),
        ]
        for (name, col), (tx, ty, tw) in zip(tlist, coords):
            self._draw_hud_pill(p, tx, ty, tw, 24, f"●  {name}", col, "#2A2A3B")

    def _draw_slide_eq(self, p: QPainter, w: float, h: float, cx: float, cy: float, ease: float, px: float, py: float):
        # Main DSP console panel + side Max-Volume Limiter meter (grounded, silky curve morph)
        box = QRectF(round(cx - 235), round(cy - 82), 376, 164)
        p.setPen(QPen(QColor("#262638"), 1.0))
        p.setBrush(QColor(12, 12, 19, 235))
        p.drawRoundedRect(box, 13, 13)

        # Auto-cycle through all 4 real EQ presets slowly & smoothly
        presets_ru = ("Сток", "Больше баса", "Тёплый", "Чистый вокал")
        presets_en = ("Stock", "Deeper Bass", "Warm", "Clear Vocals")
        shapes = (
            [-8, 10, -4, -3, -7, -10, -7],
            [-40, 22, -5, -7, -11, -16, -9],
            [-26, 4, -12, -8, -4, 12, 18],
            [-8, 22, -22, -26, -18, -18, -6],
        )
        phase_f = (self._t * 0.17) % 4.0
        i0 = int(phase_f)
        i1 = (i0 + 1) % 4
        frac = phase_f - i0
        # Smoothstep hold-then-morph so user can admire each preset clearly
        u = max(0.0, min(1.0, (frac - 0.55) / 0.45))
        sm = u * u * (3.0 - 2.0 * u)
        active_name = (presets_ru if self._lang == "ru" else presets_en)[i1 if sm > 0.5 else i0]

        # Console header label + active preset pill
        f_hd = QFont("Menlo", 8)
        f_hd.setBold(True)
        p.setFont(f_hd)
        p.setPen(QColor("#71717A"))
        p.drawText(QRectF(box.left() + 14, box.top() + 9, 150, 18), Qt.AlignmentFlag.AlignVCenter, "DSP EQ • NORMAL / BASS")
        self._draw_hud_pill(p, box.right() - 122, box.top() + 7, 110, 21, active_name, "#F5D08A", "#52432A")

        # Grid & zero line
        mid_y = box.top() + 92
        p.setPen(QPen(QColor("#232334"), 1.0))
        p.drawLine(QPointF(box.left() + 16, mid_y), QPointF(box.right() - 16, mid_y))

        # Live subtle FFT spectrum bars behind the EQ curve
        p.setPen(Qt.PenStyle.NoPen)
        for bi in range(24):
            bx = box.left() + 22 + bi * ((box.width() - 44) / 24.0)
            fh = (6.0 + 26.0 * (0.5 + 0.5 * math.sin(self._t * 3.6 + bi * 0.65))) * ease
            p.setBrush(QColor(168, 85, 247, 28))
            p.drawRoundedRect(QRectF(bx, box.bottom() - 22 - fh, 7.0, fh), 2, 2)

        xs = [box.left() + 28 + i * ((box.width() - 56) / 6.0) for i in range(7)]

        def _curve(ys):
            pts = [QPointF(xs[i], mid_y + ys[i] * ease) for i in range(7)]
            path = QPainterPath(pts[0])
            for i in range(1, len(pts)):
                mx = (pts[i - 1].x() + pts[i].x()) * 0.5
                path.cubicTo(QPointF(mx, pts[i - 1].y()), QPointF(mx, pts[i].y()), pts[i])
            return path, pts

        s_path, _ = _curve(shapes[0])
        p.setPen(QPen(QColor("#4B4B5C"), 1.2, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(s_path)

        cur_y = [shapes[i0][i] * (1.0 - sm) + shapes[i1][i] * sm for i in range(7)]
        e_path, e_pts = _curve(cur_y)
        fill = QPainterPath(e_path)
        fill.lineTo(e_pts[-1].x(), box.bottom() - 20)
        fill.lineTo(e_pts[0].x(), box.bottom() - 20)
        fill.closeSubpath()
        grad = QLinearGradient(box.left(), box.top() + 34, box.right(), box.bottom() - 18)
        grad.setColorAt(0.0, QColor(245, 208, 138, 72))
        grad.setColorAt(1.0, QColor(168, 85, 247, 45))
        p.fillPath(fill, grad)

        l_grad = QLinearGradient(box.left(), 0, box.right(), 0)
        l_grad.setColorAt(0.0, QColor("#F5D08A"))
        l_grad.setColorAt(1.0, QColor("#C084FC"))
        p.setPen(QPen(l_grad, 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(e_path)

        for idx, pt in enumerate(e_pts):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(245, 208, 138, 55) if idx == 0 else QColor(192, 132, 252, 55))
            p.drawEllipse(pt, 7.0, 7.0)
            p.setPen(QPen(QColor("#09090B"), 1.4))
            p.setBrush(QColor("#F5D08A" if idx == 0 else "#E9D5FF"))
            p.drawEllipse(pt, 3.6, 3.6)

        # Frequency axis labels
        f_ax = QFont("Menlo", 7)
        p.setFont(f_ax)
        p.setPen(QColor("#52525B"))
        for xx, lbl in zip(xs, ("80", "190", "600", "1.6k", "1.9k", "6.7k", "17k")):
            p.drawText(QRectF(xx - 16, box.bottom() - 17, 32, 13), Qt.AlignmentFlag.AlignCenter, lbl)

        # Side Max-Volume Limiter meter card (showing clean 85% ceiling clamp)
        lim_box = QRectF(box.right() + 12, box.top(), 84, 164)
        p.setPen(QPen(QColor("#262638"), 1.0))
        p.setBrush(QColor(12, 12, 19, 235))
        p.drawRoundedRect(lim_box, 13, 13)
        p.setFont(f_hd)
        p.setPen(QColor("#F5D08A"))
        p.drawText(QRectF(lim_box.left(), lim_box.top() + 8, lim_box.width(), 16), Qt.AlignmentFlag.AlignCenter, "LIMITER")
        p.setPen(QColor("#FAFAFA"))
        p.drawText(QRectF(lim_box.left(), lim_box.bottom() - 22, lim_box.width(), 16), Qt.AlignmentFlag.AlignCenter, "85% MAX")

        meter_top = lim_box.top() + 30
        meter_h = 104.0
        ceil_y = meter_top + meter_h * 0.22
        raw_lvl = 0.55 + 0.42 * abs(math.sin(self._t * 2.4))
        clamped_lvl = min(0.78, raw_lvl) * ease
        bar_h = meter_h * clamped_lvl
        # Meter track
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1B1B26"))
        p.drawRoundedRect(QRectF(lim_box.center().x() - 10, meter_top, 20, meter_h), 6, 6)
        # Active level bar
        m_grad = QLinearGradient(0, meter_top + meter_h, 0, ceil_y)
        m_grad.setColorAt(0.0, QColor("#34D399"))
        m_grad.setColorAt(0.65, QColor("#A855F7"))
        m_grad.setColorAt(1.0, QColor("#F5D08A"))
        p.setBrush(m_grad)
        p.drawRoundedRect(QRectF(lim_box.center().x() - 10, meter_top + meter_h - bar_h, 20, bar_h), 6, 6)
        # Glowing ceiling bar
        p.setPen(QPen(QColor("#F5D08A"), 2.0))
        p.drawLine(QPointF(lim_box.left() + 14, ceil_y), QPointF(lim_box.right() - 14, ceil_y))

    def _draw_slide_holiday(self, p: QPainter, w: float, h: float, cx: float, cy: float, ease: float, px: float, py: float):
        # Soft Northern Lights aurora ribbon waving in background
        aur = QPainterPath()
        aur.moveTo(0, h * 0.35)
        for xi in range(0, int(w) + 20, 24):
            yy = h * 0.34 + math.sin(xi * 0.012 + self._t * 0.9) * 18.0 + py * 0.25
            aur.lineTo(xi, yy)
        aur.lineTo(w, 0)
        aur.lineTo(0, 0)
        aur.closeSubpath()
        ag = QLinearGradient(0, 0, w, h * 0.45)
        ag.setColorAt(0.0, QColor(52, 211, 153, 32))
        ag.setColorAt(0.5, QColor(168, 85, 247, 38))
        ag.setColorAt(1.0, QColor(125, 211, 252, 34))
        p.fillPath(aur, ag)

        # Delicate festive micro-garland draped across the top of the stage
        wire = QPainterPath()
        wire.moveTo(16.0, 8.0)
        wire.quadTo(w * 0.27, 28.0, cx, 12.0)
        wire.quadTo(w * 0.73, 28.0, w - 16.0, 8.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 48), 1.0))
        p.drawPath(wire)
        cols = (QColor("#F5D08A"), QColor("#C4B5FD"), QColor("#BAE6FD"))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(13):
            pt = wire.pointAtPercent(0.05 + i * 0.075)
            tw = 0.52 + 0.48 * math.sin(self._t * 2.1 + i * 0.85)
            c = cols[i % 3]
            g = QRadialGradient(pt, 10.5)
            g.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), int(145 * tw)))
            g.setColorAt(1.0, QColor(c.red(), c.green(), c.blue(), 0))
            p.setBrush(g)
            p.drawEllipse(pt, 10.5, 10.5)
            p.setBrush(QColor(c.red(), c.green(), c.blue(), int(240 * tw)))
            p.drawEllipse(pt, 2.3, 2.3)

        # Centerpiece: calmly orbiting OTA update progress ring + glowing emblem
        ocx, ocy = cx, cy + 12
        for rad, spd, col in ((56.0, 9.0, QColor(125, 211, 252, 90)), (74.0, -6.0, QColor(245, 208, 138, 65))):
            p.save()
            p.translate(ocx, ocy)
            p.rotate(self._t * spd)
            p.setPen(QPen(col, 1.15, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, 0), rad * ease, rad * ease)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(rad * ease, 0), 2.8, 2.8)
            p.restore()

        # Animated sweeping OTA arc
        arc_r = 42.0 * ease
        arc_rect = QRectF(ocx - arc_r, ocy - arc_r, arc_r * 2, arc_r * 2)
        p.setPen(QPen(QColor("#34D399"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        span = int((0.35 + 0.55 * (0.5 + 0.5 * math.sin(self._t * 0.9))) * 360 * 16)
        start_a = int((-self._t * 32.0) * 16)
        p.drawArc(arc_rect, start_a, span)

        tile = QRectF(round(ocx - 30), round(ocy - 30), 60, 60)
        p.setPen(QPen(QColor(245, 208, 138, 155), 1.4))
        p.setBrush(QColor(22, 20, 34, 240))
        p.drawRoundedRect(tile, 16, 16)
        p.drawPixmap(int(ocx - 15), int(ocy - 15), render_pixmap("sparkles", "#F5D08A", 30))

        # Crisp grounded HUD pills (zero jitter)
        self._draw_hud_pill(p, round(cx - 262), round(cy + 4), 146, 24, "OTA • SHA-256 ✓", "#6EE7B7", "#234E3F")
        self._draw_hud_pill(p, round(cx + 116), round(cy + 4), 144, 24, "❄  HOLIDAY v1.2", "#F5D08A", "#52432A")


class OnboardingSheet(QFrame):
    """Monolithic in-window 4-slide animated obsidian onboarding show with real speaker & live audio."""

    lang_changed = Signal(str)
    preview_requested = Signal()
    finished = Signal()

    def __init__(self, lang: str, strings: dict, version: str, parent=None):
        super().__init__(parent)
        self._lang = lang if lang in ("ru", "en") else "ru"
        self._strings = strings
        self._version = version
        self._idx = 0

        self.setObjectName("ObSheet")
        self.setFixedSize(656, 588)
        self.setStyleSheet(
            "QFrame#ObSheet { background-color: #0B0B11; border: 1px solid #2A2A3B; border-radius: 18px; color: #FAFAFA; }"
            "QLabel { background: transparent; border: none; }"
            "QPushButton#PrimaryBtn { background: #F4F4F5; color: #09090B; border: none; border-radius: 9px; padding: 9px 22px; font-size: 13px; font-weight: 600; }"
            "QPushButton#PrimaryBtn:hover { background: #FFFFFF; }"
            "QPushButton#SecondaryBtn { background: #16161D; color: #E4E4E7; border: 1px solid #272733; border-radius: 9px; padding: 8px 16px; font-size: 13px; font-weight: 500; }"
            "QPushButton#SecondaryBtn:hover { background: #1E1E28; }"
            "QPushButton#GhostBtn { background: transparent; color: #71717A; border: none; padding: 7px 10px; font-size: 12.5px; }"
            "QPushButton#GhostBtn:hover { color: #D4D4D8; }"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        # Top header bar: festive version pill + live RU / EN switcher
        top = QHBoxLayout()
        self._pill = QLabel(f"❄  MiMute v{version}")
        self._pill.setStyleSheet(
            "background: rgba(245, 208, 138, 0.10); border: 1px solid rgba(245, 208, 138, 0.30); "
            "color: #F5D08A; border-radius: 12px; padding: 4px 13px; "
            "font-family: 'Menlo', monospace; font-size: 11px; font-weight: 600;"
        )
        lang_box = QHBoxLayout()
        lang_box.setSpacing(4)
        self._btn_ru = QPushButton("RU")
        self._btn_en = QPushButton("EN")
        for b, code in ((self._btn_ru, "ru"), (self._btn_en, "en")):
            b.setFixedSize(38, 26)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, c=code: self._set_lang(c))
            lang_box.addWidget(b)
        top.addWidget(self._pill)
        top.addStretch(1)
        top.addLayout(lang_box)
        root.addLayout(top)

        # Main showcase card
        self._card = QFrame()
        self._card.setObjectName("ObCard")
        self._card.setStyleSheet(
            "QFrame#ObCard { background: #101017; border: 1px solid #202030; border-radius: 15px; }"
        )
        cl = QVBoxLayout(self._card)
        cl.setContentsMargins(14, 14, 14, 16)
        cl.setSpacing(10)

        self._stage = OnboardingVisualStage(self._card)
        self._stage.setLang(self._lang)
        cl.addWidget(self._stage)

        self._text_box = QWidget(self._card)
        self._text_box.setStyleSheet("background: transparent;")
        self._text_fx = QGraphicsOpacityEffect(self._text_box)
        self._text_fx.setOpacity(1.0)
        self._text_box.setGraphicsEffect(self._text_fx)
        self._fade_anim = QPropertyAnimation(self._text_fx, b"opacity", self)
        self._fade_anim.setDuration(250)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        tl = QVBoxLayout(self._text_box)
        tl.setContentsMargins(16, 0, 16, 0)
        tl.setSpacing(7)

        self._slide_tag = QLabel()
        self._slide_tag.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._slide_title = QLabel()
        self._slide_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._slide_title.setWordWrap(True)
        self._slide_title.setStyleSheet(
            "font-size: 21px; font-weight: 600; color: #FAFAFA; letter-spacing: -0.5px;"
        )
        self._slide_body = QLabel()
        self._slide_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._slide_body.setWordWrap(True)
        self._slide_body.setStyleSheet("font-size: 13px; color: #A1A1AA;")

        self._btn_try_sound = QPushButton()
        self._btn_try_sound.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_try_sound.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_try_sound.setIcon(render_icon("play", "#E9D5FF", 12))
        self._btn_try_sound.setStyleSheet(
            "QPushButton { background: rgba(168, 85, 247, 0.16); color: #F3E8FF; "
            "border: 1px solid rgba(192, 132, 252, 0.42); border-radius: 15px; "
            "padding: 6px 16px; font-size: 12px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(168, 85, 247, 0.28); border-color: #C084FC; color: #FFFFFF; }"
        )
        self._btn_try_sound.clicked.connect(self._on_try_sound)
        self._btn_try_sound.setVisible(False)

        self._slide_note = QLabel()
        self._slide_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._slide_note.setWordWrap(True)
        self._slide_note.setStyleSheet(
            "background: #151520; border: 1px solid #262636; border-radius: 10px; "
            "padding: 8px 14px; font-size: 11.5px; color: #D4D4D8;"
        )

        tl.addWidget(self._slide_tag)
        tl.addWidget(self._slide_title)
        tl.addWidget(self._slide_body)
        tl.addWidget(self._btn_try_sound, 0, Qt.AlignmentFlag.AlignHCenter)
        tl.addWidget(self._slide_note)
        cl.addWidget(self._text_box, 1)
        root.addWidget(self._card, 1)

        dots_row = QHBoxLayout()
        dots_row.setSpacing(7)
        dots_row.addStretch(1)
        self._dots: List[QPushButton] = []
        for i in range(4):
            d = QPushButton()
            d.setFixedHeight(6)
            d.setCursor(Qt.CursorShape.PointingHandCursor)
            d.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            d.clicked.connect(lambda _=False, idx=i: self._jump(idx))
            dots_row.addWidget(d)
            self._dots.append(d)
        dots_row.addStretch(1)
        root.addLayout(dots_row)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self._btn_skip = QPushButton()
        self._btn_skip.setObjectName("GhostBtn")
        self._btn_skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_skip.clicked.connect(self._finish)

        self._btn_back = QPushButton()
        self._btn_back.setObjectName("SecondaryBtn")
        self._btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_back.clicked.connect(self._prev)

        self._btn_next = QPushButton()
        self._btn_next.setObjectName("PrimaryBtn")
        self._btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_next.clicked.connect(self._next)

        foot.addWidget(self._btn_skip)
        foot.addStretch(1)
        foot.addWidget(self._btn_back)
        foot.addWidget(self._btn_next)
        root.addLayout(foot)

        self._render_slide(animate=False)
        self._stage.start()

    def stop_animations(self):
        self._stage.stop()

    def _finish(self):
        self._stage.stop()
        self.finished.emit()

    def _on_try_sound(self):
        self._stage.triggerAudioPulse()
        self.preview_requested.emit()

    def handle_modal_key(self, event) -> bool:
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._next()
            return True
        if event.key() == Qt.Key.Key_Left:
            self._prev()
            return True
        if event.key() == Qt.Key.Key_Space and self._idx == 1:
            self._on_try_sound()
            return True
        return False

    def _t(self, key: str) -> str:
        return self._strings[self._lang][key]

    def _set_lang(self, lang: str):
        if lang == self._lang:
            return
        self._lang = lang
        self._stage.setLang(lang)
        self.lang_changed.emit(lang)
        self._render_slide(animate=False)

    def _jump(self, idx: int):
        if idx != self._idx:
            self._idx = idx
            self._render_slide(animate=True)

    def _prev(self):
        if self._idx > 0:
            self._idx -= 1
            self._render_slide(animate=True)

    def _next(self):
        if self._idx < 3:
            self._idx += 1
            self._render_slide(animate=True)
        else:
            self._finish()

    def _render_slide(self, animate: bool = True):
        for b, code in ((self._btn_ru, "ru"), (self._btn_en, "en")):
            active = code == self._lang
            b.setStyleSheet(
                f"QPushButton {{ background: {'#F4F4F5' if active else '#15151C'}; "
                f"color: {'#09090B' if active else '#A1A1AA'}; "
                f"border: 1px solid {'#F4F4F5' if active else '#262632'}; "
                "border-radius: 6px; font-size: 11px; font-weight: 600; }"
            )

        slides = [
            ("ob_s1_tag", "ob_s1_title", "ob_s1_body", "ob_s1_note", "#6EE7B7"),
            ("ob_s2_tag", "ob_s2_title", "ob_s2_body", "ob_s2_note", "#C084FC"),
            ("ob_s3_tag", "ob_s3_title", "ob_s3_body", "ob_s3_note", "#F5D08A"),
            ("ob_s4_tag", "ob_s4_title", "ob_s4_body", "ob_s4_note", "#7DD3FC"),
        ]
        tagk, tk, bk, nk, tag_col = slides[self._idx]
        self._stage.setSlide(self._idx)
        self._slide_tag.setStyleSheet(
            f"font-family: 'Menlo', monospace; font-size: 10px; font-weight: 600; "
            f"color: {tag_col}; letter-spacing: 0.9px;"
        )
        self._slide_tag.setText(self._t(tagk))
        self._slide_title.setText(self._t(tk))
        self._slide_body.setText(self._t(bk))
        self._slide_note.setText(self._t(nk))
        self._btn_try_sound.setText(" " + self._t("ob_try_sound"))
        self._btn_try_sound.setVisible(self._idx == 1)

        if animate:
            self._fade_anim.stop()
            self._fade_anim.setStartValue(0.05)
            self._fade_anim.setEndValue(1.0)
            self._fade_anim.start()
        else:
            self._text_fx.setOpacity(1.0)

        for i, d in enumerate(self._dots):
            if i == self._idx:
                d.setFixedWidth(28)
                d.setStyleSheet(f"QPushButton {{ background: {tag_col}; border: none; border-radius: 3px; }}")
            else:
                d.setFixedWidth(7)
                d.setStyleSheet(
                    "QPushButton { background: #2C2C3A; border: none; border-radius: 3px; }"
                    "QPushButton:hover { background: #525268; }"
                )

        self._btn_skip.setText(self._t("ob_skip"))
        self._btn_skip.setVisible(self._idx < 3)
        self._btn_back.setText(self._t("ob_back"))
        self._btn_back.setVisible(self._idx > 0)
        self._btn_next.setText(self._t("ob_done" if self._idx == 3 else "ob_next"))

