"""MiMute — PurpleFlow × Raycast inspired firmware studio for Xiaomi MDZ-36-DB."""
import copy
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QGuiApplication, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMainWindow,
    QPlainTextEdit, QPushButton, QScrollArea, QTableWidget,
    QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
)

from assets.icons import render_icon, render_pixmap
from core.audio_preview import play_wav, stop_preview
from core.config_ops import (
    EQ_FILTER_HIGHSHELF, EQ_FILTER_LOWSHELF, EQ_GAIN_MAX_TENTHS, EQ_GAIN_MIN_TENTHS,
    EQ_GAIN_RECOMMENDED_MAX_TENTHS, EQ_GAIN_STEP_TENTHS, EQ_GROUP_DEEP_BASS,
    EQ_GROUP_NORMAL, SpeakerConfig, VOL_CEILING_CHOICES, apply_eq_preset, count_eq_changes,
    detect_eq_preset,
)
from core.firmware_ops import (
    BackupInfo, DryRunResult, FirmwareReport, FlashResult, SoundOptions,
    build_patched_image, dry_run_flash, dump_stock_backup,
    extract_all_tts_clips, find_existing_backup, flash_and_verify,
    inspect_firmware_details, inspect_logical_image, render_event_preview_wav,
    render_preview_wav, render_slot_preview_wav,
)
from core.paths import app_data_dir, bundle_root, presets_dir
from core.profiles import (
    apply_state_dict, delete_profile, list_profiles, load_last_state_dict,
    load_profile_dict, save_last_state, save_profile,
)
from core.sdk_bootstrap import download_and_verify_loaders, loaders_ready
from core.ui_prefs import UiPrefs, load_ui_prefs, save_ui_prefs
from core.updater import (
    APP_VERSION, ApplyResult, UpdateInfo, apply_downloaded_update,
    download_and_verify_update, fetch_latest_update, format_release_notes_html,
)
from core.usb_transport import AdfuClient, probe_usb_state
from core.voice_slots import (
    SLOTS_EQ_NAMES, SLOTS_TWS, VOICE_BY_SLOT, VOICE_GROUPS, VOICE_LABELS, VOICE_SLOTS,
    get_voice_audio, get_voice_mode, is_battery_pct_quieter, set_battery_pct_quieter,
    set_digit_beep_flags, set_tws_and_eq_mode, set_voice_audio, set_voice_mode,
)
from core.voice_themes import (
    VoiceTheme, apply_voice_theme, delete_user_theme, detach_voice_theme,
    detect_active_theme_id, import_voice_theme_zip, list_voice_themes,
)
from ui.i18n import STRINGS
from ui.theme import QSS
from ui.widgets import (
    AnimatedProgress, AudioDropZone, EqCurvePreview, EventModeRow, InWindowModalHost, MiniDot,
    ObsidianComboBox, ObsidianInputSheet, ObsidianStatusSheet, OnboardingSheet, PassportTile, PurpleFlowCard,
    RaycastSoundRow, SegmentedChipBar, SidebarNavRow, SliderRow,
    SmoothStackedWidget, ToggleRow, UpdateHintPopover, VersionBadge,
    VoiceSlotRow, WinterOverlayWidget,
)

SUPPORT_URL = "https://github.com/mikemaz-dev/MiMute"

# Page indices
PAGE_HOME = 0
PAGE_BACKUP = 1
PAGE_SOUND = 2
PAGE_SETTINGS = 3
PAGE_FLASH = 4
PAGE_INSPECTOR = 5
PAGE_RECOVERY = 6


class TaskWorker(QThread):
    progress = Signal(int, str)
    log = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable):
        super().__init__()
        self._fn = fn
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self):
        try:
            res = self._fn(
                on_progress=lambda p, t: self.progress.emit(p, t),
                on_log=lambda m: self.log.emit(m),
                cancel_check=self.is_cancelled,
            )
            self.succeeded.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateCheckWorker(QThread):
    found = Signal(object)   # UpdateInfo or None
    failed = Signal(str)

    def run(self):
        try:
            self.found.emit(fetch_latest_update(APP_VERSION))
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateDownloadWorker(QThread):
    progress = Signal(int, str)
    succeeded = Signal(object)   # ApplyResult
    failed = Signal(str)

    def __init__(self, info: UpdateInfo, parent=None):
        super().__init__(parent)
        self._info = info
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            dl = download_and_verify_update(
                self._info,
                on_progress=lambda p, m: self.progress.emit(p, m),
                cancel_check=lambda: self._cancelled,
            )
            self.progress.emit(99, "Installing…")
            res = apply_downloaded_update(dl.path, self._info)
            self.progress.emit(100, res.message)
            self.succeeded.emit(res)
        except InterruptedError:
            self.failed.emit("__cancelled__")
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateSheet(QFrame):
    """Monolithic in-window obsidian modal with SHA-256 verified OTA downloader & installer."""

    finished = Signal(bool)       # True if app should quit for auto-relaunch
    busy_changed = Signal(bool)   # True while download is running (locks scrim dismiss)

    def __init__(self, info: UpdateInfo, t_fn: Callable, lang: str = "ru", parent=None):
        super().__init__(parent)
        self._info = info
        self._t = t_fn
        self._lang = lang
        self._worker: Optional[UpdateDownloadWorker] = None
        self.should_quit = False
        self._can_auto = info.install_mode in ("mac_app", "win_exe") and bool(info.asset_url)

        self.setObjectName("UpdateModalSheet")
        self.setFixedWidth(568)
        self.setStyleSheet(
            QSS
            + "QFrame#UpdateModalSheet { background-color: #0E0E15; border: 1px solid #2A2A3B; border-radius: 18px; color: #FAFAFA; }"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(13)

        hdr = QHBoxLayout()
        hdr.setSpacing(12)
        ico = QLabel()
        ico.setFixedSize(38, 38)
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico.setStyleSheet(
            "background: rgba(168, 85, 247, 0.14); border: 1px solid rgba(192, 132, 252, 0.34); border-radius: 10px;"
        )
        ico.setPixmap(render_pixmap("download", "#D8B4FE", 17))
        tbox = QVBoxLayout()
        tbox.setSpacing(3)
        title = QLabel(t_fn("upd_title"))
        title.setStyleSheet("font-size: 16.5px; font-weight: 600; color: #FAFAFA; letter-spacing: -0.2px;")
        sub = QLabel(t_fn("upd_sub", cur=APP_VERSION, new=info.latest_version))
        sub.setStyleSheet("font-size: 12.5px; color: #A1A1AA;")
        tbox.addWidget(title)
        tbox.addWidget(sub)
        ver_pill = QLabel(f"v{info.latest_version}")
        ver_pill.setStyleSheet(
            "background: rgba(168, 85, 247, 0.16); border: 1px solid rgba(192, 132, 252, 0.38); "
            "color: #E9D5FF; border-radius: 7px; padding: 3px 9px; "
            "font-family: 'Menlo', 'Consolas', monospace; font-size: 11px; font-weight: 600;"
        )
        hdr.addWidget(ico)
        hdr.addLayout(tbox, 1)
        hdr.addWidget(ver_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(hdr)

        if info.asset_url:
            mode_txt = t_fn("upd_mode_auto" if self._can_auto else "upd_mode_open")
            if info.asset_size > 0:
                mode_txt += f"  •  {info.asset_size / (1024 * 1024):.1f} MB"
            mode_lbl = QLabel(mode_txt)
            mode_lbl.setWordWrap(True)
            mode_lbl.setStyleSheet(
                "background: rgba(52, 211, 153, 0.06); border: 1px solid rgba(52, 211, 153, 0.22); "
                "border-radius: 8px; padding: 7px 11px; color: #6EE7B7; font-size: 11.5px;"
            )
            lay.addWidget(mode_lbl)

        notes_hdr = QLabel(t_fn("upd_whats_new"))
        notes_hdr.setObjectName("SectionLabel")
        lay.addWidget(notes_hdr)

        notes_card = QFrame()
        notes_card.setObjectName("UpdNotesCard")
        notes_card.setStyleSheet(
            "QFrame#UpdNotesCard { background-color: #111119; border: 1px solid #1F1F2C; border-radius: 11px; }"
        )
        ncl = QVBoxLayout(notes_card)
        ncl.setContentsMargins(14, 12, 10, 12)
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setFrameShape(QFrame.Shape.NoFrame)
        notes.setFixedHeight(225)
        notes.setStyleSheet(
            "QTextBrowser { background: transparent; border: none; color: #D4D4D8; "
            "selection-background-color: #A855F7; selection-color: #FFFFFF; }"
        )
        notes.setHtml(format_release_notes_html(info.notes, t_fn("upd_notes_empty"), lang=self._lang))
        ncl.addWidget(notes)
        lay.addWidget(notes_card)

        self._prog = AnimatedProgress()
        self._prog.setVisible(False)
        lay.addWidget(self._prog)

        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setVisible(False)
        self._status.setStyleSheet("font-size: 12px; color: #A1A1AA;")
        lay.addWidget(self._status)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self._btn_gh = QPushButton(t_fn("upd_btn_github"))
        self._btn_gh.setObjectName("GhostBtn")
        self._btn_gh.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_gh.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(info.release_url)))

        self._btn_later = QPushButton(t_fn("upd_btn_later"))
        self._btn_later.setObjectName("SecondaryBtn")
        self._btn_later.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_later.clicked.connect(self._on_cancel_or_later)

        btn_key = "upd_btn_install" if self._can_auto else "upd_btn_download"
        self._btn_action = QPushButton(t_fn(btn_key, new=info.latest_version))
        self._btn_action.setObjectName("PrimaryBtn")
        self._btn_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_action.clicked.connect(self._on_start_update)

        btns.addWidget(self._btn_gh)
        btns.addStretch(1)
        btns.addWidget(self._btn_later)
        btns.addWidget(self._btn_action)
        lay.addLayout(btns)

    def stop_animations(self):
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(1200)

    def _on_cancel_or_later(self):
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self._btn_later.setEnabled(False)
            return
        self.finished.emit(False)

    def _on_start_update(self):
        if not self._info.asset_url:
            QDesktopServices.openUrl(QUrl(self._info.release_url))
            self.finished.emit(False)
            return
        self.busy_changed.emit(True)
        self._prog.setVisible(True)
        self._prog.setProgress(2, "…")
        self._status.setVisible(False)
        self._btn_action.setEnabled(False)
        self._btn_later.setText(self._t("upd_btn_cancel"))
        self._btn_later.setEnabled(True)

        w = UpdateDownloadWorker(self._info, self)
        self._worker = w
        w.progress.connect(lambda p, m: self._prog.setProgress(p, m))
        w.succeeded.connect(self._on_update_done)
        w.failed.connect(self._on_update_fail)
        w.start()

    def _on_update_done(self, res: ApplyResult):
        self.busy_changed.emit(False)
        if res.should_quit:
            self._status.setStyleSheet("font-size: 12px; color: #34D399; font-weight: 500;")
            self._status.setText(self._t("upd_status_installing"))
            self._status.setVisible(True)
            self.should_quit = True
            QTimer.singleShot(350, lambda: self.finished.emit(True))
        else:
            self._status.setStyleSheet("font-size: 12px; color: #34D399;")
            self._status.setText(self._t("upd_status_opened", msg=res.message))
            self._status.setVisible(True)
            self._btn_later.setText(self._t("upd_btn_later"))
            self._btn_later.setEnabled(True)
            self._btn_action.setEnabled(True)

    def _on_update_fail(self, err: str):
        self.busy_changed.emit(False)
        self._btn_later.setText(self._t("upd_btn_later"))
        self._btn_later.setEnabled(True)
        self._btn_action.setEnabled(True)
        if err == "__cancelled__":
            self._prog.setVisible(False)
            self._status.setVisible(False)
            return
        self._prog.setProgress(0, "Error", error=True)
        self._status.setStyleSheet("font-size: 12px; color: #FCA5A5;")
        self._status.setText(self._t("upd_err", err=err))
        self._status.setVisible(True)
        self._btn_action.setText(self._t("upd_btn_retry"))


class MiMuteWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.ui_prefs: UiPrefs = load_ui_prefs()
        self.lang = self.ui_prefs.lang
        self.worker: Optional[TaskWorker] = None
        self.sdk_ok = loaders_ready()
        self.backup_info: Optional[BackupInfo] = find_existing_backup()
        self.fw_report: Optional[FirmwareReport] = None
        self.stock_cfg: Optional[SpeakerConfig] = None
        self.edit_cfg: Optional[SpeakerConfig] = None
        self.patched_info: Optional[BackupInfo] = None
        self.build_summary: List[str] = []
        self.dry_run_ok = False
        self.sound_opts = SoundOptions(poweron_preset="soft_jbl", poweron_db=-21)
        self.recovery_info: Optional[BackupInfo] = self.backup_info
        self._suppress_autosave = True
        self._saved_state_dict: Optional[dict] = load_last_state_dict()
        self._active_profile_name: Optional[str] = None
        self._available_update: Optional[UpdateInfo] = None
        self._voice_themes: List[VoiceTheme] = []
        self._slot_rows: dict = {}
        self._slot_group_headers: dict = {}
        self._active_eq_group: str = EQ_GROUP_NORMAL
        self._eq_band_sliders: dict = {}
        if self._saved_state_dict:
            self.sound_opts, _ = apply_state_dict(self._saved_state_dict, None)

        self.setWindowTitle(f"MiMute v{APP_VERSION}")
        self.resize(1060, 740)
        self.setMinimumSize(920, 640)
        self.setStyleSheet(QSS)

        icon_path = bundle_root() / "assets" / ("MiMute.icns" if sys.platform == "darwin" else "app_icon.svg")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._build_ui()
        self._build_native_menubar()
        self._bind_shortcuts()

        # Subtle click-through New Year garland + snow overlay (auto Dec 20 - Jan 14, 1-click toggle)
        cw = self.centralWidget()
        self.winter_overlay = WinterOverlayWidget(cw)
        self.winter_overlay.setGeometry(cw.rect())
        self.winter_overlay.setFestiveEnabled(self.ui_prefs.effective_winter_fx())

        # Monolithic in-window modal backdrop host (all onboarding/update/status/about sheets live here)
        self.modal_host = InWindowModalHost(cw)
        self.modal_host.setGeometry(cw.rect())

        self._refresh_themes_combo()
        self._restore_sound_widgets()
        self._refresh_profiles_combo()

        if self.backup_info:
            self._load_backup_report(self.backup_info.path)

        self._suppress_autosave = False
        self._apply_lang()
        self._sync_state()

        self._usb_timer = QTimer(self)
        self._usb_timer.timeout.connect(self._poll_usb)
        self._usb_timer.start(650)
        self._poll_usb()

        self._upd_worker: Optional[UpdateCheckWorker] = None
        self._ver_hover_timer = QTimer(self)
        self._ver_hover_timer.setSingleShot(True)
        self._ver_hover_timer.timeout.connect(self._show_ver_popover)
        QTimer.singleShot(1400, lambda: self._check_updates(silent=True))
        if not self.ui_prefs.onboarding_done and os.environ.get("MIMUTE_SKIP_ONBOARDING") != "1":
            QTimer.singleShot(260, self._show_onboarding)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cw = self.centralWidget()
        if cw is not None:
            if hasattr(self, "winter_overlay"):
                self.winter_overlay.setGeometry(cw.rect())
                if self.winter_overlay.isVisible():
                    self.winter_overlay.raise_()
            if hasattr(self, "modal_host"):
                self.modal_host.setGeometry(cw.rect())
                if self.modal_host.isVisible():
                    self.modal_host.raise_()
        if hasattr(self, "ver_popover") and self.ver_popover.isVisible():
            self.ver_popover.reposition(self.ver_badge)

    def t(self, key: str, **kw) -> str:
        s = STRINGS[self.lang][key]
        return s.format(**kw) if kw else s

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("RootWindow")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Left Sidebar (PurpleFlow minimal obsidian) ───────────────────
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(14, 18, 14, 14)
        sb.setSpacing(4)

        brand = QHBoxLayout()
        brand.setContentsMargins(6, 0, 6, 0)
        brand.setSpacing(9)
        logo = QLabel()
        logo.setFixedSize(26, 26)
        logo_px = QPixmap(str(bundle_root() / "assets" / "app_icon_256.png")).scaled(
            52, 52, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        logo_px.setDevicePixelRatio(2.0)
        logo.setPixmap(logo_px)
        brand_name = QLabel("MiMute")
        brand_name.setStyleSheet("font-size: 14.5px; font-weight: 600; color: #FAFAFA; letter-spacing: -0.2px;")
        self.ver_badge = VersionBadge(f"v{APP_VERSION}")
        self.ver_badge.clicked.connect(self._on_ver_badge_clicked)
        self.ver_badge.hover_changed.connect(self._on_ver_badge_hover)
        brand.addWidget(logo)
        brand.addWidget(brand_name)
        brand.addStretch(1)
        brand.addWidget(self.ver_badge)
        sb.addLayout(brand)
        sb.addSpacing(20)

        self.ver_popover = UpdateHintPopover(self)
        self.ver_popover.clicked.connect(self._on_ver_badge_clicked)

        self.nav_home = SidebarNavRow("home", "", "⌘1")
        self.nav_backup = SidebarNavRow("shield", "", "⌘2")
        self.nav_sound = SidebarNavRow("music", "", "⌘3")
        self.nav_settings = SidebarNavRow("sliders", "", "⌘4")
        self.nav_flash = SidebarNavRow("bolt", "", "⌘5")
        self.nav_inspector = SidebarNavRow("search", "", "⌘6")
        self.nav_recovery = SidebarNavRow("recovery", "", "⌘7")

        self._navs = [
            self.nav_home, self.nav_backup, self.nav_sound,
            self.nav_settings, self.nav_flash, self.nav_inspector, self.nav_recovery,
        ]
        for idx in range(5):
            self._navs[idx].clicked.connect(lambda i=idx: self._switch_page(i))
            sb.addWidget(self._navs[idx])

        sb.addSpacing(10)
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background: #1B1B21;")
        sb.addWidget(sep)
        sb.addSpacing(10)

        for idx in (PAGE_INSPECTOR, PAGE_RECOVERY):
            self._navs[idx].clicked.connect(lambda i=idx: self._switch_page(i))
            sb.addWidget(self._navs[idx])

        sb.addStretch(1)

        # Subtle monochrome Star on GitHub pill
        self.btn_support = QPushButton()
        self.btn_support.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_support.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_support.setIcon(render_icon("star", "#F5D08A", 14))
        self.btn_support.setStyleSheet(
            "QPushButton { background: #131319; color: #D4D4D8; border: 1px solid #22222C; "
            "border-radius: 8px; padding: 6px 10px; font-size: 12px; font-weight: 500; text-align: left; }"
            "QPushButton:hover { background: #181822; color: #F5D08A; border-color: rgba(245, 208, 138, 0.36); }"
        )
        self.btn_support.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(SUPPORT_URL)))
        sb.addWidget(self.btn_support)
        sb.addSpacing(4)

        util_row = QHBoxLayout()
        util_row.setSpacing(5)
        self.btn_open_data = QPushButton()
        self.btn_open_data.setObjectName("GhostBtn")
        self.btn_open_data.setFixedHeight(28)
        self.btn_open_data.setIcon(render_icon("folder", "#71717A", 14))
        self.btn_open_data.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_data.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_open_data.clicked.connect(self._open_data_folder)

        self.btn_winter = QPushButton()
        self.btn_winter.setFixedSize(28, 28)
        self.btn_winter.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_winter.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_winter.clicked.connect(self._toggle_winter_fx)

        self.btn_lang = QPushButton(self.lang.upper())
        self.btn_lang.setFixedSize(36, 28)
        self.btn_lang.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lang.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_lang.setStyleSheet(
            "QPushButton { background: #16161C; color: #A1A1AA; border: 1px solid #24242E; "
            "border-radius: 6px; padding: 0; font-size: 11px; font-weight: 600; text-align: center; }"
            "QPushButton:hover { color: #FAFAFA; border-color: #343442; }"
        )
        self.btn_lang.clicked.connect(self._toggle_lang)
        util_row.addWidget(self.btn_open_data, 1, Qt.AlignmentFlag.AlignVCenter)
        util_row.addWidget(self.btn_winter, 0, Qt.AlignmentFlag.AlignVCenter)
        util_row.addWidget(self.btn_lang, 0, Qt.AlignmentFlag.AlignVCenter)
        sb.addLayout(util_row)

        sb.addSpacing(6)
        strip = QHBoxLayout()
        strip.setContentsMargins(4, 2, 4, 0)
        strip.setSpacing(8)
        self._dot_iokit, lbl_io = self._mini_status("usb", "#34D399")
        self._dot_sdk, lbl_sdk = self._mini_status("sdk", "#3F3F46")
        self._dot_bak, lbl_bak = self._mini_status("bak", "#3F3F46")
        self._dot_adfu, lbl_adfu = self._mini_status("adfu", "#3F3F46")
        for w_item in (lbl_io, lbl_sdk, lbl_bak, lbl_adfu):
            strip.addWidget(w_item)
        strip.addStretch(1)
        sb.addLayout(strip)

        outer.addWidget(sidebar)

        # ── Main Area ────────────────────────────────────────────────────
        main_col = QVBoxLayout()
        main_col.setContentsMargins(0, 0, 0, 0)
        main_col.setSpacing(0)

        self.stack = SmoothStackedWidget()
        self.stack.addWidget(self._wrap_scroll(self._build_page_home()))
        self.stack.addWidget(self._wrap_scroll(self._build_page_backup()))
        self.stack.addWidget(self._wrap_scroll(self._build_page_sound()))
        self.stack.addWidget(self._wrap_scroll(self._build_page_settings()))
        self.stack.addWidget(self._wrap_scroll(self._build_page_flash()))
        self.stack.addWidget(self._wrap_scroll(self._build_page_inspector()))
        self.stack.addWidget(self._wrap_scroll(self._build_page_recovery()))
        main_col.addWidget(self.stack, 1)

        # Collapsible technical log panel
        self.log_panel = QFrame()
        self.log_panel.setStyleSheet("background: #0B0B0E; border-top: 1px solid #1B1B21;")
        lp = QVBoxLayout(self.log_panel)
        lp.setContentsMargins(20, 10, 20, 10)
        lp.setSpacing(6)
        ltop = QHBoxLayout()
        lbl_lt = QLabel("CONSOLE")
        lbl_lt.setObjectName("SectionLabel")
        self.btn_log_copy = QPushButton()
        self.btn_log_copy.setObjectName("GhostBtn")
        self.btn_log_copy.clicked.connect(self._copy_log)
        ltop.addWidget(lbl_lt)
        ltop.addStretch(1)
        ltop.addWidget(self.btn_log_copy)
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("LogView")
        self.log_view.setReadOnly(True)
        self.log_view.setFixedHeight(125)
        lp.addLayout(ltop)
        lp.addWidget(self.log_view)
        self.log_panel.setVisible(False)
        main_col.addWidget(self.log_panel)

        # Raycast-style bottom action bar
        footer = QFrame()
        footer.setObjectName("ActionFooter")
        footer.setFixedHeight(42)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(18, 0, 18, 0)
        fl.setSpacing(10)

        self.footer_adfu_dot = MiniDot("#3F3F46", pulsing=False)
        self.footer_adfu_lbl = QLabel()
        self.footer_adfu_lbl.setStyleSheet("font-size: 12px; color: #71717A;")

        self.btn_log_toggle = QPushButton()
        self.btn_log_toggle.setObjectName("GhostBtn")
        self.btn_log_toggle.setIcon(render_icon("terminal", "#71717A", 13))
        self.btn_log_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_log_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_log_toggle.clicked.connect(self._toggle_log)

        fl.addWidget(self.footer_adfu_dot)
        fl.addWidget(self.footer_adfu_lbl)
        fl.addSpacing(8)
        fl.addWidget(self.btn_log_toggle)
        fl.addStretch(1)

        self._hint_play_lbl = QLabel()
        self._hint_play_lbl.setStyleSheet("font-size: 11.5px; color: #52525B;")
        self._key_space = QLabel("Space")
        self._key_space.setObjectName("Keycap")
        self._key_space.setFixedHeight(22)
        self._key_space.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint_nav_lbl = QLabel()
        self._hint_nav_lbl.setStyleSheet("font-size: 11.5px; color: #52525B;")
        k_cmd = QLabel("⌘1–7")
        k_cmd.setObjectName("Keycap")
        k_cmd.setFixedHeight(22)
        k_cmd.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fl.addWidget(self._hint_play_lbl)
        fl.addWidget(self._key_space)
        fl.addSpacing(8)
        fl.addWidget(self._hint_nav_lbl)
        fl.addWidget(k_cmd)

        main_col.addWidget(footer)
        outer.addLayout(main_col, 1)

    def _mini_status(self, name: str, color: str):
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        dot = MiniDot(color)
        lbl = QLabel(name)
        lbl.setStyleSheet("font-size: 10.5px; color: #71717A; font-family: 'Menlo', monospace;")
        lay.addWidget(dot)
        lay.addWidget(lbl)
        return dot, box

    def _wrap_scroll(self, inner: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sc.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        host.setObjectName("ScrollHost")
        host.setStyleSheet("QWidget#ScrollHost { background: transparent; }")
        hl = QHBoxLayout(host)
        hl.setContentsMargins(28, 0, 28, 0)
        inner.setMaximumWidth(756)
        inner.setMinimumWidth(520)
        hl.addStretch(1)
        hl.addWidget(inner, 10)
        hl.addStretch(1)
        sc.setWidget(host)
        return sc

    # ── Page 0: Overview (static single-screen dashboard, zero scrolling) ──
    def _build_page_home(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 22, 0, 14)
        lay.setSpacing(12)

        self.home_hero = QLabel()
        self.home_hero.setObjectName("HeroTitle")
        self.home_hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.home_sub = QLabel()
        self.home_sub.setObjectName("PageSubtitle")
        self.home_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.home_sub.setWordWrap(True)
        lay.addWidget(self.home_hero)
        lay.addWidget(self.home_sub)
        lay.addSpacing(2)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.card_backup = PurpleFlowCard("shield")
        self.card_sound = PurpleFlowCard("music")
        self.card_settings = PurpleFlowCard("sliders")
        self.card_backup.clicked.connect(lambda: self._switch_page(PAGE_BACKUP))
        self.card_sound.clicked.connect(lambda: self._switch_page(PAGE_SOUND))
        self.card_settings.clicked.connect(lambda: self._switch_page(PAGE_SETTINGS))
        cards.addWidget(self.card_backup, 1)
        cards.addWidget(self.card_sound, 1)
        cards.addWidget(self.card_settings, 1)
        lay.addLayout(cards)

        # Full-width action bar (SDK download when missing, Flash & Recovery when ready)
        self.home_bar = QFrame()
        self.home_bar.setObjectName("SurfaceCard")
        hb = QVBoxLayout(self.home_bar)
        hb.setContentsMargins(15, 11, 15, 11)
        hb.setSpacing(8)

        hrow = QHBoxLayout()
        hrow.setSpacing(12)
        self.home_bar_ico = QLabel()
        self.home_bar_ico.setFixedSize(34, 34)
        self.home_bar_ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.home_bar_ico.setStyleSheet("background: #1A1A21; border: 1px solid #272731; border-radius: 9px;")
        htxt = QVBoxLayout()
        htxt.setSpacing(2)
        self.home_bar_title = QLabel()
        self.home_bar_title.setObjectName("CardTitle")
        self.home_bar_desc = QLabel()
        self.home_bar_desc.setObjectName("CardBody")
        self.home_bar_desc.setWordWrap(True)
        htxt.addWidget(self.home_bar_title)
        htxt.addWidget(self.home_bar_desc)

        self.btn_home_sdk = QPushButton()
        self.btn_home_sdk.setObjectName("PrimaryBtn")
        self.btn_home_sdk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_home_sdk.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_home_sdk.clicked.connect(self._run_sdk_download)

        self.btn_home_flash = QPushButton()
        self.btn_home_flash.setObjectName("PrimaryBtn")
        self.btn_home_flash.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_home_flash.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_home_flash.clicked.connect(lambda: self._switch_page(PAGE_FLASH))

        self.btn_home_rec = QPushButton()
        self.btn_home_rec.setObjectName("SecondaryBtn")
        self.btn_home_rec.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_home_rec.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_home_rec.clicked.connect(lambda: self._switch_page(PAGE_RECOVERY))

        hrow.addWidget(self.home_bar_ico)
        hrow.addLayout(htxt, 1)
        hrow.addWidget(self.btn_home_sdk)
        hrow.addWidget(self.btn_home_flash)
        hrow.addWidget(self.btn_home_rec)
        hb.addLayout(hrow)

        self.sdk_progress = AnimatedProgress()
        self.sdk_progress.setVisible(False)
        hb.addWidget(self.sdk_progress)
        lay.addWidget(self.home_bar)

        lay.addSpacing(2)
        self.home_status_hdr = QLabel()
        self.home_status_hdr.setObjectName("SectionLabel")
        lay.addWidget(self.home_status_hdr)

        self.row_st_sdk_dot, self.row_st_sdk_lbl, self.row_st_sdk_val, r1 = self._status_row("download")
        self.row_st_bak_dot, self.row_st_bak_lbl, self.row_st_bak_val, r2 = self._status_row("shield")
        self.row_st_cfg_dot, self.row_st_cfg_lbl, self.row_st_cfg_val, r3 = self._status_row("sliders")
        self.row_st_bld_dot, self.row_st_bld_lbl, self.row_st_bld_val, r4 = self._status_row("bolt")
        for r in (r1, r2, r3, r4):
            lay.addWidget(r)

        lay.addStretch(1)
        return w

    def _status_row(self, icon_name: str):
        f = QFrame()
        f.setStyleSheet("QFrame { background: transparent; border-bottom: 1px solid #16161C; }")
        hl = QHBoxLayout(f)
        hl.setContentsMargins(4, 6, 4, 6)
        hl.setSpacing(10)
        ic = QLabel()
        ic.setFixedSize(26, 26)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setStyleSheet("background: #14141A; border: 1px solid #202029; border-radius: 7px;")
        ic.setPixmap(render_pixmap(icon_name, "#A1A1AA", 13))
        lbl = QLabel()
        lbl.setStyleSheet("font-size: 13px; color: #E4E4E7; border: none;")
        dot = MiniDot("#3F3F46")
        val = QLabel()
        val.setStyleSheet("font-size: 12px; color: #71717A; border: none;")
        hl.addWidget(ic)
        hl.addWidget(lbl, 1)
        hl.addWidget(dot)
        hl.addWidget(val)
        return dot, lbl, val, f

    # ── Page 1: Stock Backup ─────────────────────────────────────────────
    def _build_page_backup(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 32, 0, 28)
        lay.setSpacing(16)

        self.s2_title = QLabel(); self.s2_title.setObjectName("PageTitle")
        self.s2_sub = QLabel(); self.s2_sub.setObjectName("PageSubtitle"); self.s2_sub.setWordWrap(True)
        lay.addWidget(self.s2_title); lay.addWidget(self.s2_sub)

        how = QFrame(); how.setObjectName("SubtleBanner")
        hl = QVBoxLayout(how); hl.setContentsMargins(18, 15, 18, 15); hl.setSpacing(8)
        hh = QHBoxLayout(); hh.setSpacing(8)
        u_ico = QLabel(); u_ico.setPixmap(render_pixmap("usb", "#C084FC", 16))
        self.s2_adfu_title = QLabel(); self.s2_adfu_title.setObjectName("CardTitle")
        hh.addWidget(u_ico); hh.addWidget(self.s2_adfu_title, 1)
        self.s2_adfu_steps = QLabel(); self.s2_adfu_steps.setWordWrap(True)
        self.s2_adfu_steps.setStyleSheet("font-size: 12.5px; color: #A1A1AA; line-height: 1.55;")
        hl.addLayout(hh); hl.addWidget(self.s2_adfu_steps)
        lay.addWidget(how)

        # USB Storage (10d6:1101) -> ADFU 1-click switch banner (shown only when storage is detected)
        self.s2_storage_banner = QFrame(); self.s2_storage_banner.setObjectName("WarnBanner")
        sbl = QHBoxLayout(self.s2_storage_banner); sbl.setContentsMargins(16, 13, 16, 13); sbl.setSpacing(12)
        stxt = QVBoxLayout(); stxt.setSpacing(3)
        self.s2_storage_title = QLabel()
        self.s2_storage_title.setStyleSheet("font-size: 13.5px; font-weight: 600; color: #FCD34D;")
        self.s2_storage_desc = QLabel(); self.s2_storage_desc.setWordWrap(True)
        self.s2_storage_desc.setStyleSheet("font-size: 12px; color: #FDE68A;")
        self.s2_switch_status = QLabel(""); self.s2_switch_status.setWordWrap(True)
        self.s2_switch_status.setStyleSheet("font-size: 11.5px; color: #D4D4D8;")
        self.s2_switch_status.setVisible(False)
        stxt.addWidget(self.s2_storage_title); stxt.addWidget(self.s2_storage_desc); stxt.addWidget(self.s2_switch_status)
        self.btn_switch_adfu = QPushButton(); self.btn_switch_adfu.setObjectName("PrimaryBtn")
        self.btn_switch_adfu.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_switch_adfu.clicked.connect(self._run_switch_storage_to_adfu)
        sbl.addLayout(stxt, 1); sbl.addWidget(self.btn_switch_adfu, 0, Qt.AlignmentFlag.AlignVCenter)
        self.s2_storage_banner.setVisible(False)
        lay.addWidget(self.s2_storage_banner)

        card = QFrame(); card.setObjectName("SurfaceCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(20, 18, 20, 18); cl.setSpacing(12)

        st_row = QHBoxLayout(); st_row.setSpacing(8)
        self.s2_dot = MiniDot("#3F3F46")
        self.s2_status_lbl = QLabel(); self.s2_status_lbl.setWordWrap(True)
        self.s2_status_lbl.setStyleSheet("font-size: 13.5px; font-weight: 500; color: #E4E4E7;")
        st_row.addWidget(self.s2_dot); st_row.addWidget(self.s2_status_lbl, 1)
        cl.addLayout(st_row)

        self.s2_hash_lbl = QLabel(); self.s2_hash_lbl.setObjectName("MonoPill"); self.s2_hash_lbl.setVisible(False)
        cl.addWidget(self.s2_hash_lbl)

        self.s2_patched_warn = QLabel()
        self.s2_patched_warn.setWordWrap(True)
        self.s2_patched_warn.setStyleSheet(
            "background: rgba(251, 191, 36, 0.08); border: 1px solid rgba(251, 191, 36, 0.28); "
            "border-radius: 8px; padding: 8px 10px; color: #FCD34D; font-size: 12px;"
        )
        self.s2_patched_warn.setVisible(False)
        cl.addWidget(self.s2_patched_warn)

        # Optional per-speaker backup label (useful for multi-speaker households)
        lbl_box = QVBoxLayout(); lbl_box.setSpacing(5)
        self.s2_label_lbl = QLabel()
        self.s2_label_lbl.setStyleSheet("font-size: 12px; color: #A1A1AA;")
        self.inp_backup_label = QLineEdit()
        self.inp_backup_label.setObjectName("ModernInput")
        self.inp_backup_label.setMaxLength(24)
        lbl_box.addWidget(self.s2_label_lbl)
        lbl_box.addWidget(self.inp_backup_label)
        cl.addLayout(lbl_box)

        self.s2_progress = AnimatedProgress(); self.s2_progress.setVisible(False)
        cl.addWidget(self.s2_progress)

        row = QHBoxLayout(); row.setSpacing(10)
        self.btn_dump = QPushButton(); self.btn_dump.setObjectName("PrimaryBtn")
        self.btn_dump.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dump.clicked.connect(self._run_dump)

        self.btn_dump_cancel = QPushButton(); self.btn_dump_cancel.setObjectName("SecondaryBtn")
        self.btn_dump_cancel.clicked.connect(self._cancel_worker); self.btn_dump_cancel.setVisible(False)

        self.btn_import_backup = QPushButton(); self.btn_import_backup.setObjectName("SecondaryBtn")
        self.btn_import_backup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_import_backup.clicked.connect(self._import_backup)

        self.btn_s2_next = QPushButton(); self.btn_s2_next.setObjectName("PrimaryBtn")
        self.btn_s2_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_s2_next.clicked.connect(lambda: self._switch_page(PAGE_SOUND))

        row.addWidget(self.btn_dump); row.addWidget(self.btn_dump_cancel)
        row.addWidget(self.btn_import_backup); row.addStretch(1); row.addWidget(self.btn_s2_next)
        cl.addLayout(row)
        lay.addWidget(card); lay.addStretch(1)
        return w

    # ── Page 2: Sound & Events (Feature 2) ───────────────────────────────
    def _build_page_sound(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 28, 0, 28)
        lay.setSpacing(14)

        self.s3_title = QLabel(); self.s3_title.setObjectName("PageTitle")
        self.s3_sub = QLabel(); self.s3_sub.setObjectName("PageSubtitle"); self.s3_sub.setWordWrap(True)
        lay.addWidget(self.s3_title); lay.addWidget(self.s3_sub)

        # Compact Profile & Auto-Save Bar
        prof_card = QFrame(); prof_card.setObjectName("SurfaceCard")
        pl = QHBoxLayout(prof_card); pl.setContentsMargins(15, 10, 15, 10); pl.setSpacing(10)
        p_ico = QLabel(); p_ico.setPixmap(render_pixmap("sliders", "#C084FC", 15))
        ptxt = QVBoxLayout(); ptxt.setSpacing(1)
        self.prof_lbl = QLabel()
        self.prof_lbl.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #F4F4F5;")
        self.prof_status_lbl = QLabel()
        self.prof_status_lbl.setStyleSheet("font-size: 11px; color: #71717A;")
        ptxt.addWidget(self.prof_lbl); ptxt.addWidget(self.prof_status_lbl)

        self.prof_combo = ObsidianComboBox()
        self.prof_combo.setMinimumWidth(165)
        self.prof_combo.currentIndexChanged.connect(self._on_profile_combo_changed)

        self.btn_prof_save = QPushButton(); self.btn_prof_save.setObjectName("SecondaryBtn")
        self.btn_prof_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prof_save.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_prof_save.clicked.connect(self._on_save_profile)

        self.btn_prof_del = QPushButton(); self.btn_prof_del.setObjectName("GhostBtn")
        self.btn_prof_del.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prof_del.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_prof_del.clicked.connect(self._on_delete_profile)

        pl.addWidget(p_ico)
        pl.addLayout(ptxt, 1)
        pl.addWidget(self.prof_combo)
        pl.addWidget(self.btn_prof_save)
        pl.addWidget(self.btn_prof_del)
        lay.addWidget(prof_card)

        self.s3_sec_poweron = QLabel(); self.s3_sec_poweron.setObjectName("SectionLabel")
        lay.addWidget(self.s3_sec_poweron)

        shell = QFrame(); shell.setObjectName("ListShell")
        sl = QVBoxLayout(shell); sl.setContentsMargins(6, 6, 6, 6); sl.setSpacing(2)

        self.preset_order = [
            ("soft_jbl", "1", True),
            ("warm_drop", "2", True),
            ("silent", "3", False),
            ("custom", "4", True),
        ]
        self.preset_cards = {}
        for pid, k, has_prev in self.preset_order:
            row = RaycastSoundRow(pid, k, has_preview=has_prev)
            row.selected.connect(self._on_select_preset)
            row.preview_requested.connect(self._on_preview_preset)
            sl.addWidget(row)
            self.preset_cards[pid] = row
        lay.addWidget(shell)

        # Live dB Volume Slider card (hidden only when Power On == silent)
        self.vol_card = QFrame(); self.vol_card.setObjectName("SurfaceCard")
        vc = QVBoxLayout(self.vol_card); vc.setContentsMargins(18, 13, 18, 13); vc.setSpacing(8)
        self.sound_db_slider = SliderRow(
            -30, -12, -21,
            fmt=lambda v: f"{v} dB",
            chips=[(-25, "-25 dB"), (-21, "-21 dB"), (-17, "-17 dB")],
        )
        self.sound_db_slider.valueChanged.connect(self._on_db_changed)
        self.btn_test_db = QPushButton()
        self.btn_test_db.setObjectName("SecondaryBtn")
        self.btn_test_db.setIcon(render_icon("play", "#E4E4E7", 12))
        self.btn_test_db.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_test_db.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_test_db.clicked.connect(lambda: self._on_preview_preset(self.sound_opts.poweron_preset))
        if self.sound_db_slider.bottom_row is not None:
            self.sound_db_slider.bottom_row.addWidget(self.btn_test_db)
        vc.addWidget(self.sound_db_slider)
        lay.addWidget(self.vol_card)

        # Drag & Drop custom audio zone
        self.drop_zone = AudioDropZone()
        self.drop_zone.file_selected.connect(self._on_custom_audio_selected)
        self.drop_zone.clicked.connect(self._pick_custom_audio)
        self.drop_zone.setVisible(False)
        lay.addWidget(self.drop_zone)

        # Voice & Sound Themes card (8 built-in themes + safe ZIP import)
        lay.addSpacing(4)
        self.s3_sec_themes = QLabel(); self.s3_sec_themes.setObjectName("SectionLabel")
        lay.addWidget(self.s3_sec_themes)

        th_card = QFrame(); th_card.setObjectName("SurfaceCard")
        thl = QVBoxLayout(th_card); thl.setContentsMargins(16, 12, 16, 12); thl.setSpacing(8)
        th_top = QHBoxLayout(); th_top.setSpacing(8)
        th_ico = QLabel(); th_ico.setPixmap(render_pixmap("sparkles", "#C084FC", 15))
        self.theme_combo = ObsidianComboBox()
        self.theme_combo.setMinimumWidth(220)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_combo_changed)

        self.btn_theme_apply = QPushButton(); self.btn_theme_apply.setObjectName("SecondaryBtn")
        self.btn_theme_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_apply.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_theme_apply.clicked.connect(self._on_apply_theme)

        self.btn_theme_import = QPushButton(); self.btn_theme_import.setObjectName("GhostBtn")
        self.btn_theme_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_import.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_theme_import.clicked.connect(self._on_import_theme_zip)

        self.btn_theme_del = QPushButton(); self.btn_theme_del.setObjectName("GhostBtn")
        self.btn_theme_del.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme_del.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_theme_del.clicked.connect(self._on_delete_theme)

        th_top.addWidget(th_ico)
        th_top.addWidget(self.theme_combo, 1)
        th_top.addWidget(self.btn_theme_apply)
        th_top.addWidget(self.btn_theme_import)
        th_top.addWidget(self.btn_theme_del)

        self.theme_desc_lbl = QLabel()
        self.theme_desc_lbl.setWordWrap(True)
        self.theme_desc_lbl.setStyleSheet("font-size: 11.5px; color: #A1A1AA;")
        self.theme_status_lbl = QLabel("")
        self.theme_status_lbl.setWordWrap(True)
        self.theme_status_lbl.setStyleSheet("font-size: 11.5px; color: #34D399;")
        self.theme_status_lbl.setVisible(False)
        thl.addLayout(th_top)
        thl.addWidget(self.theme_desc_lbl)
        thl.addWidget(self.theme_status_lbl)
        lay.addWidget(th_card)

        # Per-Event Matrix card
        lay.addSpacing(4)
        self.s3_sec_events = QLabel(); self.s3_sec_events.setObjectName("SectionLabel")
        lay.addWidget(self.s3_sec_events)

        ev_card = QFrame(); ev_card.setObjectName("SurfaceCard")
        el = QVBoxLayout(ev_card); el.setContentsMargins(18, 10, 18, 12); el.setSpacing(4)

        self.ev_pwroff = EventModeRow()
        self.ev_pwroff.mode_changed.connect(lambda m: self._on_event_mode("poweroff", m))
        self.ev_pwroff.custom_pick_requested.connect(lambda: self._pick_event_audio("poweroff"))
        self.ev_pwroff.file_dropped.connect(lambda p: self._on_event_custom_audio("poweroff", p))
        self.ev_pwroff.preview_requested.connect(lambda: self._on_preview_event("poweroff"))

        self.ev_bt = EventModeRow()
        self.ev_bt.mode_changed.connect(lambda m: self._on_event_mode("bt_conn", m))
        self.ev_bt.custom_pick_requested.connect(lambda: self._pick_event_audio("bt_conn"))
        self.ev_bt.file_dropped.connect(lambda p: self._on_event_custom_audio("bt_conn", p))
        self.ev_bt.preview_requested.connect(lambda: self._on_preview_event("bt_conn"))

        self.ev_batt = EventModeRow()
        self.ev_batt.mode_changed.connect(lambda m: self._on_event_mode("batt_low", m))
        self.ev_batt.custom_pick_requested.connect(lambda: self._pick_event_audio("batt_low"))
        self.ev_batt.file_dropped.connect(lambda p: self._on_event_custom_audio("batt_low", p))
        self.ev_batt.preview_requested.connect(lambda: self._on_preview_event("batt_low"))

        self.toggle_quieter_batt = ToggleRow("", checked=False)
        self.toggle_quieter_batt.toggled.connect(self._on_quieter_batt_toggle)
        self.toggle_quieter_tws = ToggleRow("", checked=False)
        self.toggle_quieter_tws.toggled.connect(self._on_quieter_tws_toggle)
        self.toggle_digits = ToggleRow("", checked=False)
        self.toggle_digits.toggled.connect(self._on_digits_toggle)
        self.toggle_beeps = ToggleRow("", checked=False)
        self.toggle_beeps.toggled.connect(self._on_beeps_toggle)

        el.addWidget(self.ev_pwroff)
        el.addWidget(self.ev_bt)
        el.addWidget(self.ev_batt)
        el.addSpacing(6)
        el.addWidget(self.toggle_quieter_batt)
        el.addWidget(self.toggle_quieter_tws)
        el.addWidget(self.toggle_digits)
        el.addWidget(self.toggle_beeps)
        lay.addWidget(ev_card)

        # Collapsible 36-Slot Advanced Editor
        self.btn_slots_toggle = QPushButton()
        self.btn_slots_toggle.setObjectName("SecondaryBtn")
        self.btn_slots_toggle.setIcon(render_icon("chevron_right", "#A1A1AA", 13))
        self.btn_slots_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_slots_toggle.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_slots_toggle.setStyleSheet(
            "QPushButton { background: #101015; color: #D4D4D8; border: 1px solid #1E1E26; "
            "border-radius: 10px; padding: 9px 14px; font-size: 12.5px; font-weight: 500; text-align: left; }"
            "QPushButton:hover { background: #14141C; border-color: #2E2E3A; color: #FAFAFA; }"
        )
        self.btn_slots_toggle.clicked.connect(self._toggle_slots_drawer)
        lay.addWidget(self.btn_slots_toggle)

        self.slots_drawer = QFrame()
        self.slots_drawer.setObjectName("SurfaceCard")
        self.slots_drawer.setVisible(False)
        sdl = QVBoxLayout(self.slots_drawer)
        sdl.setContentsMargins(14, 12, 14, 14)
        sdl.setSpacing(6)
        self.s3_slots_hint = QLabel()
        self.s3_slots_hint.setWordWrap(True)
        self.s3_slots_hint.setStyleSheet("font-size: 11.5px; color: #71717A; padding-bottom: 4px;")
        sdl.addWidget(self.s3_slots_hint)

        by_group = {}
        for spec in VOICE_SLOTS:
            by_group.setdefault(spec.group, []).append(spec)
        for gid, _ru, _en in VOICE_GROUPS:
            gh = QLabel()
            gh.setObjectName("SectionLabel")
            gh.setStyleSheet("margin-top: 8px; margin-bottom: 2px;")
            sdl.addWidget(gh)
            self._slot_group_headers[gid] = gh
            for spec in by_group.get(gid, []):
                row = VoiceSlotRow(spec.slot, spec.pid)
                row.mode_changed.connect(self._on_slot_mode_changed)
                row.custom_pick_requested.connect(self._pick_slot_audio)
                row.file_dropped.connect(self._on_slot_custom_audio)
                row.preview_requested.connect(self._on_preview_slot)
                sdl.addWidget(row)
                self._slot_rows[spec.slot] = row
        lay.addWidget(self.slots_drawer)

        self.s3_audio_err = QLabel("")
        self.s3_audio_err.setWordWrap(True)
        self.s3_audio_err.setStyleSheet("color: #FCA5A5; font-size: 12px;")
        self.s3_audio_err.setVisible(False)
        lay.addWidget(self.s3_audio_err)

        cta = QHBoxLayout(); cta.setSpacing(10)
        self.s3_built_lbl = QLabel("")
        self.s3_built_lbl.setWordWrap(True)
        self.s3_built_lbl.setStyleSheet("color: #34D399; font-size: 12.5px; font-weight: 500;")
        self.btn_to_settings = QPushButton(); self.btn_to_settings.setObjectName("SecondaryBtn")
        self.btn_to_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_to_settings.clicked.connect(lambda: self._switch_page(PAGE_SETTINGS))
        self.btn_build = QPushButton(); self.btn_build.setObjectName("PrimaryBtn")
        self.btn_build.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_build.clicked.connect(self._run_build)
        cta.addWidget(self.s3_built_lbl, 1)
        cta.addWidget(self.btn_to_settings)
        cta.addWidget(self.btn_build)
        lay.addLayout(cta)
        lay.addStretch(1)
        return w

    # ── Page 3: Speaker Settings / CONFIG.BIN (Features 1 & 3) ───────────
    def _build_page_settings(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 28, 0, 28)
        lay.setSpacing(14)

        self.cfg_title = QLabel(); self.cfg_title.setObjectName("PageTitle")
        self.cfg_sub = QLabel(); self.cfg_sub.setObjectName("PageSubtitle"); self.cfg_sub.setWordWrap(True)
        lay.addWidget(self.cfg_title); lay.addWidget(self.cfg_sub)

        self.cfg_unavail_lbl = QLabel()
        self.cfg_unavail_lbl.setObjectName("SubtleBanner")
        self.cfg_unavail_lbl.setWordWrap(True)
        self.cfg_unavail_lbl.setStyleSheet("padding: 14px; color: #FCD34D; font-size: 13px;")
        self.cfg_unavail_lbl.setVisible(False)
        lay.addWidget(self.cfg_unavail_lbl)

        self.cfg_body = QWidget()
        bl = QVBoxLayout(self.cfg_body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(14)

        # Card 1: Bluetooth Name
        bt_card = QFrame(); bt_card.setObjectName("SurfaceCard")
        btl = QVBoxLayout(bt_card); btl.setContentsMargins(18, 16, 18, 16); btl.setSpacing(8)
        bh = QHBoxLayout(); bh.setSpacing(8)
        b_ico = QLabel(); b_ico.setPixmap(render_pixmap("bluetooth", "#C084FC", 16))
        self.cfg_bt_hdr = QLabel(); self.cfg_bt_hdr.setObjectName("CardTitle")
        self.cfg_bt_cnt = QLabel("0 / 26")
        self.cfg_bt_cnt.setStyleSheet("font-family: 'Menlo', monospace; font-size: 11px; color: #71717A;")
        bh.addWidget(b_ico); bh.addWidget(self.cfg_bt_hdr, 1); bh.addWidget(self.cfg_bt_cnt)

        self.cfg_bt_desc = QLabel(); self.cfg_bt_desc.setObjectName("CardBody"); self.cfg_bt_desc.setWordWrap(True)
        self.inp_bt_name = QLineEdit()
        self.inp_bt_name.setObjectName("ModernInput")
        self.inp_bt_name.setMaxLength(26)
        self.inp_bt_name.textChanged.connect(self._on_bt_name_changed)

        self.cfg_bt_err = QLabel()
        self.cfg_bt_err.setStyleSheet("color: #FCA5A5; font-size: 11.5px;")
        self.cfg_bt_err.setVisible(False)

        self.cfg_bt_vram_note = QLabel()
        self.cfg_bt_vram_note.setWordWrap(True)
        self.cfg_bt_vram_note.setStyleSheet(
            "background: rgba(251, 191, 36, 0.06); border: 1px solid rgba(251, 191, 36, 0.22); "
            "border-radius: 8px; padding: 8px 10px; color: #FCD34D; font-size: 11.5px;"
        )

        btl.addLayout(bh); btl.addWidget(self.cfg_bt_desc); btl.addWidget(self.inp_bt_name)
        btl.addWidget(self.cfg_bt_err); btl.addWidget(self.cfg_bt_vram_note)
        bl.addWidget(bt_card)

        # Card 2: Auto Power-Off Timers (Feature 3 — user's favorite!)
        tm_card = QFrame(); tm_card.setObjectName("SurfaceCard")
        tml = QVBoxLayout(tm_card); tml.setContentsMargins(18, 16, 18, 16); tml.setSpacing(12)
        th = QHBoxLayout(); th.setSpacing(8)
        t_ico = QLabel(); t_ico.setPixmap(render_pixmap("clock", "#6EE7B7", 16))
        self.cfg_timer_hdr = QLabel(); self.cfg_timer_hdr.setObjectName("CardTitle")
        th.addWidget(t_ico); th.addWidget(self.cfg_timer_hdr, 1)
        self.cfg_timer_desc = QLabel(); self.cfg_timer_desc.setObjectName("CardBody"); self.cfg_timer_desc.setWordWrap(True)

        self.sl_idle = SliderRow(
            1, 120, 9,
            fmt=lambda v: self.t("cfg_min_unit", v=v),
            chips=[(9, "9"), (30, "30"), (60, "60"), (120, "120")],
        )
        self.sl_idle.valueChanged.connect(self._on_cfg_slider)

        self.sl_wait = SliderRow(
            1, 120, 9,
            fmt=lambda v: self.t("cfg_min_unit", v=v),
            chips=[(9, "9"), (30, "30"), (60, "60"), (120, "120")],
        )
        self.sl_wait.valueChanged.connect(self._on_cfg_slider)

        tml.addLayout(th); tml.addWidget(self.cfg_timer_desc)
        tml.addWidget(self.sl_idle)
        tml.addSpacing(4)
        tml.addWidget(self.sl_wait)
        bl.addWidget(tm_card)

        # Card 3: Startup Volume & Safety Limits
        vl_card = QFrame(); vl_card.setObjectName("SurfaceCard")
        vll = QVBoxLayout(vl_card); vll.setContentsMargins(18, 16, 18, 16); vll.setSpacing(11)
        vh = QHBoxLayout(); vh.setSpacing(8)
        v_ico = QLabel(); v_ico.setPixmap(render_pixmap("volume", "#93C5FD", 16))
        self.cfg_vol_hdr = QLabel(); self.cfg_vol_hdr.setObjectName("CardTitle")
        vh.addWidget(v_ico); vh.addWidget(self.cfg_vol_hdr, 1)
        self.cfg_vol_desc = QLabel(); self.cfg_vol_desc.setObjectName("CardBody"); self.cfg_vol_desc.setWordWrap(True)

        vol_fmt = lambda v: self.t("cfg_vol_unit", v=v, pct=round(v * 100 / 31))
        self.sl_defvol = SliderRow(0, 31, 16, fmt=vol_fmt)
        self.sl_defvol.valueChanged.connect(self._on_cfg_slider)

        self.chk_rstvol = ToggleRow("", checked=False)
        self.chk_rstvol.toggled.connect(self._on_cfg_slider)

        self.sl_maxvol = SliderRow(0, 31, 31, fmt=vol_fmt)
        self.sl_maxvol.valueChanged.connect(self._on_maxvol_changed)

        self.sl_minvol = SliderRow(0, 31, 0, fmt=vol_fmt)
        self.sl_minvol.valueChanged.connect(self._on_minvol_changed)

        vll.addLayout(vh); vll.addWidget(self.cfg_vol_desc)
        vll.addWidget(self.sl_defvol)
        vll.addWidget(self.chk_rstvol)
        vll.addWidget(self.sl_maxvol)
        vll.addWidget(self.sl_minvol)
        bl.addWidget(vl_card)

        # Card 4: Max Volume Ceiling Limiter (DAE_DRC_VOL_GRADE)
        self.lim_card = QFrame(); self.lim_card.setObjectName("SurfaceCard")
        lml = QVBoxLayout(self.lim_card); lml.setContentsMargins(18, 16, 18, 16); lml.setSpacing(10)
        lh = QHBoxLayout(); lh.setSpacing(8)
        l_ico = QLabel(); l_ico.setPixmap(render_pixmap("shield", "#F5D08A", 16))
        self.cfg_lim_hdr = QLabel(); self.cfg_lim_hdr.setObjectName("CardTitle")
        lh.addWidget(l_ico); lh.addWidget(self.cfg_lim_hdr, 1)
        self.cfg_lim_desc = QLabel(); self.cfg_lim_desc.setObjectName("CardBody"); self.cfg_lim_desc.setWordWrap(True)
        self.lim_chips = SegmentedChipBar([(p, f"{p}%") for p in VOL_CEILING_CHOICES])
        self.lim_chips.changed.connect(self._on_vol_ceiling_changed)
        lml.addLayout(lh); lml.addWidget(self.cfg_lim_desc); lml.addWidget(self.lim_chips)
        bl.addWidget(self.lim_card)

        # Card 5: Parametric DSP Equalizer (Normal 305..318 & Deep Bass 605..618)
        self.eq_card = QFrame(); self.eq_card.setObjectName("SurfaceCard")
        eql = QVBoxLayout(self.eq_card); eql.setContentsMargins(18, 16, 18, 16); eql.setSpacing(11)
        eh = QHBoxLayout(); eh.setSpacing(8)
        e_ico = QLabel(); e_ico.setPixmap(render_pixmap("equalizer", "#C084FC", 16))
        self.cfg_eq_hdr = QLabel(); self.cfg_eq_hdr.setObjectName("CardTitle")
        self.btn_eq_reset_bank = QPushButton(); self.btn_eq_reset_bank.setObjectName("GhostBtn")
        self.btn_eq_reset_bank.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_eq_reset_bank.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_eq_reset_bank.clicked.connect(self._on_eq_reset_bank)
        eh.addWidget(e_ico); eh.addWidget(self.cfg_eq_hdr, 1); eh.addWidget(self.btn_eq_reset_bank)
        self.cfg_eq_desc = QLabel(); self.cfg_eq_desc.setObjectName("CardBody"); self.cfg_eq_desc.setWordWrap(True)

        self.cfg_eq_unavail = QLabel()
        self.cfg_eq_unavail.setStyleSheet("color: #71717A; font-size: 12px;")
        self.cfg_eq_unavail.setVisible(False)

        self.eq_inner = QWidget()
        eil = QVBoxLayout(self.eq_inner); eil.setContentsMargins(0, 0, 0, 0); eil.setSpacing(10)
        eq_bar = QHBoxLayout(); eq_bar.setSpacing(8)
        self.eq_bank_chips = SegmentedChipBar([
            (EQ_GROUP_NORMAL, "Normal"),
            (EQ_GROUP_DEEP_BASS, "Deep Bass"),
        ])
        self.eq_bank_chips.changed.connect(self._on_eq_bank_changed)
        eq_bar.addWidget(self.eq_bank_chips)
        eq_bar.addStretch(1)

        self.eq_preset_btns = {}
        for pkey in ("stock", "deeper_bass", "warm", "clear_vocals"):
            b = QPushButton()
            b.setObjectName("EqPresetBtn")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setProperty("active", False)
            b.clicked.connect(lambda _=False, k=pkey: self._on_apply_eq_preset(k))
            eq_bar.addWidget(b)
            self.eq_preset_btns[pkey] = b

        self.eq_custom_pill = QLabel()
        self.eq_custom_pill.setStyleSheet(
            "background: rgba(245, 208, 138, 0.14); color: #F5D08A; "
            "border: 1px solid rgba(245, 208, 138, 0.36); border-radius: 7px; "
            "padding: 3px 9px; font-size: 11px; font-weight: 600;"
        )
        self.eq_custom_pill.setVisible(False)
        eq_bar.addWidget(self.eq_custom_pill)

        self.eq_curve = EqCurvePreview()
        self.eq_warn_lbl = QLabel()
        self.eq_warn_lbl.setWordWrap(True)
        self.eq_warn_lbl.setStyleSheet(
            "background: rgba(251, 191, 36, 0.06); border: 1px solid rgba(251, 191, 36, 0.24); "
            "border-radius: 8px; padding: 7px 10px; color: #FCD34D; font-size: 11.5px;"
        )
        self.eq_warn_lbl.setVisible(False)

        self.eq_bands_host = QWidget()
        self.eq_bands_lay = QVBoxLayout(self.eq_bands_host)
        self.eq_bands_lay.setContentsMargins(0, 2, 0, 0)
        self.eq_bands_lay.setSpacing(8)

        eil.addLayout(eq_bar)
        eil.addWidget(self.eq_curve)
        eil.addWidget(self.eq_warn_lbl)
        eil.addWidget(self.eq_bands_host)

        eql.addLayout(eh); eql.addWidget(self.cfg_eq_desc); eql.addWidget(self.cfg_eq_unavail); eql.addWidget(self.eq_inner)
        bl.addWidget(self.eq_card)

        # Bottom CTA row
        crow = QHBoxLayout(); crow.setSpacing(10)
        self.btn_cfg_reset = QPushButton(); self.btn_cfg_reset.setObjectName("SecondaryBtn")
        self.btn_cfg_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cfg_reset.clicked.connect(self._reset_cfg_to_stock)

        self.cfg_err_lbl = QLabel("")
        self.cfg_err_lbl.setWordWrap(True)
        self.cfg_err_lbl.setStyleSheet("color: #FCA5A5; font-size: 12px;")

        self.btn_cfg_build = QPushButton(); self.btn_cfg_build.setObjectName("PrimaryBtn")
        self.btn_cfg_build.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cfg_build.clicked.connect(self._run_build)

        crow.addWidget(self.btn_cfg_reset)
        crow.addWidget(self.cfg_err_lbl, 1)
        crow.addWidget(self.btn_cfg_build)
        bl.addLayout(crow)

        lay.addWidget(self.cfg_body)
        lay.addStretch(1)
        return w

    # ── Page 4: Dry-Run & Flash ──────────────────────────────────────────
    def _build_page_flash(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 32, 0, 28)
        lay.setSpacing(14)

        self.s4_title = QLabel(); self.s4_title.setObjectName("PageTitle")
        self.s4_sub = QLabel(); self.s4_sub.setObjectName("PageSubtitle"); self.s4_sub.setWordWrap(True)
        lay.addWidget(self.s4_title); lay.addWidget(self.s4_sub)

        # Build diff summary banner
        self.diff_card = QFrame(); self.diff_card.setObjectName("SubtleBanner")
        dfl = QVBoxLayout(self.diff_card); dfl.setContentsMargins(18, 13, 18, 13); dfl.setSpacing(6)
        self.s4_diff_title = QLabel(); self.s4_diff_title.setObjectName("CardTitle")
        self.s4_diff_body = QLabel(""); self.s4_diff_body.setWordWrap(True)
        self.s4_diff_body.setStyleSheet("font-size: 12px; color: #A1A1AA; font-family: 'Menlo', monospace;")
        dfl.addWidget(self.s4_diff_title); dfl.addWidget(self.s4_diff_body)
        self.diff_card.setVisible(False)
        lay.addWidget(self.diff_card)

        dry = QFrame(); dry.setObjectName("SurfaceCard")
        dl = QVBoxLayout(dry); dl.setContentsMargins(20, 16, 20, 16); dl.setSpacing(10)
        self.s4_dry_title = QLabel(); self.s4_dry_title.setObjectName("CardTitle")
        self.s4_dry_desc = QLabel(); self.s4_dry_desc.setObjectName("CardBody"); self.s4_dry_desc.setWordWrap(True)
        self.s4_dry_status = QLabel(""); self.s4_dry_status.setStyleSheet("color: #34D399; font-size: 12.5px; font-weight: 500;"); self.s4_dry_status.setVisible(False)
        self.s4_dry_prog = AnimatedProgress(); self.s4_dry_prog.setVisible(False)
        dr = QHBoxLayout()
        self.btn_dry_run = QPushButton(); self.btn_dry_run.setObjectName("SecondaryBtn")
        self.btn_dry_run.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_dry_run.clicked.connect(self._run_dry_run)
        self.btn_dry_cancel = QPushButton(); self.btn_dry_cancel.setObjectName("GhostBtn")
        self.btn_dry_cancel.clicked.connect(self._cancel_worker); self.btn_dry_cancel.setVisible(False)
        dr.addWidget(self.btn_dry_run); dr.addWidget(self.btn_dry_cancel); dr.addStretch(1)
        dl.addWidget(self.s4_dry_title); dl.addWidget(self.s4_dry_desc); dl.addWidget(self.s4_dry_status)
        dl.addWidget(self.s4_dry_prog); dl.addLayout(dr)
        lay.addWidget(dry)

        wc = QFrame(); wc.setObjectName("SurfaceCard")
        wl = QVBoxLayout(wc); wl.setContentsMargins(20, 16, 20, 16); wl.setSpacing(10)
        self.s4_write_title = QLabel(); self.s4_write_title.setObjectName("CardTitle")
        self.s4_reset_tip = QLabel(); self.s4_reset_tip.setObjectName("CardBody"); self.s4_reset_tip.setWordWrap(True)
        self.chk_battery = ToggleRow("", checked=False)
        self.chk_cable = ToggleRow("", checked=False)
        self.chk_battery.toggled.connect(lambda _: self._sync_state())
        self.chk_cable.toggled.connect(lambda _: self._sync_state())
        self.s4_write_prog = AnimatedProgress(); self.s4_write_prog.setVisible(False)
        wr = QHBoxLayout()
        self.btn_flash = QPushButton(); self.btn_flash.setObjectName("PrimaryBtn")
        self.btn_flash.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_flash.clicked.connect(self._run_flash)
        self.btn_flash_cancel = QPushButton(); self.btn_flash_cancel.setObjectName("GhostBtn")
        self.btn_flash_cancel.clicked.connect(self._cancel_worker); self.btn_flash_cancel.setVisible(False)
        wr.addWidget(self.btn_flash); wr.addWidget(self.btn_flash_cancel); wr.addStretch(1)
        wl.addWidget(self.s4_write_title); wl.addWidget(self.s4_reset_tip)
        wl.addWidget(self.chk_battery); wl.addWidget(self.chk_cable); wl.addWidget(self.s4_write_prog)
        wl.addSpacing(4); wl.addLayout(wr)
        lay.addWidget(wc)

        self.verdict_card = QFrame(); self.verdict_card.setObjectName("SuccessBanner")
        vl = QVBoxLayout(self.verdict_card); vl.setContentsMargins(18, 14, 18, 14); vl.setSpacing(5)
        self.verdict_title = QLabel(); self.verdict_title.setStyleSheet("font-size: 15px; font-weight: 600; color: #6EE7B7;")
        self.verdict_desc = QLabel(); self.verdict_desc.setWordWrap(True); self.verdict_desc.setStyleSheet("font-size: 12.5px; color: #D1FAE5;")
        vl.addWidget(self.verdict_title); vl.addWidget(self.verdict_desc)
        self.verdict_card.setVisible(False)
        lay.addWidget(self.verdict_card)
        lay.addStretch(1)
        return w

    # ── Page 5: Firmware Inspector (Feature 4) ───────────────────────────
    def _build_page_inspector(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 28, 0, 28)
        lay.setSpacing(14)

        self.ins_title = QLabel(); self.ins_title.setObjectName("PageTitle")
        self.ins_sub = QLabel(); self.ins_sub.setObjectName("PageSubtitle"); self.ins_sub.setWordWrap(True)
        lay.addWidget(self.ins_title); lay.addWidget(self.ins_sub)

        self.ins_passport_hdr = QLabel(); self.ins_passport_hdr.setObjectName("SectionLabel")
        lay.addWidget(self.ins_passport_hdr)

        grid = QGridLayout(); grid.setSpacing(10)
        self.tile_fw = PassportTile()
        self.tile_sdk = PassportTile()
        self.tile_bt = PassportTile()
        self.tile_timers = PassportTile()
        self.tile_vol = PassportTile()
        self.tile_tts = PassportTile()
        for idx, tile in enumerate((self.tile_fw, self.tile_sdk, self.tile_bt, self.tile_timers, self.tile_vol, self.tile_tts)):
            grid.addWidget(tile, idx // 3, idx % 3)
        lay.addLayout(grid)

        # Extract all 37 clips card
        ext_card = QFrame(); ext_card.setObjectName("SurfaceCard")
        el = QVBoxLayout(ext_card); el.setContentsMargins(18, 14, 18, 14); el.setSpacing(8)
        erow = QHBoxLayout(); erow.setSpacing(12)
        e_ico = QLabel(); e_ico.setFixedSize(34, 34); e_ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        e_ico.setStyleSheet("background: #1A1A21; border: 1px solid #272731; border-radius: 9px;")
        e_ico.setPixmap(render_pixmap("music", "#C084FC", 16))
        etxt = QVBoxLayout(); etxt.setSpacing(2)
        self.ins_ext_title = QLabel(); self.ins_ext_title.setObjectName("CardTitle")
        self.ins_ext_desc = QLabel(); self.ins_ext_desc.setObjectName("CardBody"); self.ins_ext_desc.setWordWrap(True)
        etxt.addWidget(self.ins_ext_title); etxt.addWidget(self.ins_ext_desc)
        self.btn_extract_tts = QPushButton(); self.btn_extract_tts.setObjectName("PrimaryBtn")
        self.btn_extract_tts.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_extract_tts.clicked.connect(self._run_extract_tts)
        erow.addWidget(e_ico); erow.addLayout(etxt, 1); erow.addWidget(self.btn_extract_tts)
        el.addLayout(erow)
        self.ins_ext_status = QLabel(""); self.ins_ext_status.setWordWrap(True)
        self.ins_ext_status.setStyleSheet("color: #34D399; font-size: 12px;")
        self.ins_ext_status.setVisible(False)
        el.addWidget(self.ins_ext_status)
        lay.addWidget(ext_card)

        # LFI 43-file checksum table
        self.ins_files_hdr = QLabel(); self.ins_files_hdr.setObjectName("SectionLabel")
        lay.addWidget(self.ins_files_hdr)

        tbl_shell = QFrame(); tbl_shell.setObjectName("ListShell")
        tl = QVBoxLayout(tbl_shell); tl.setContentsMargins(6, 6, 6, 6)
        self.ins_table = QTableWidget(0, 4)
        self.ins_table.setObjectName("InspectorTable")
        self.ins_table.setAlternatingRowColors(True)
        self.ins_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ins_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.ins_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.ins_table.verticalHeader().setVisible(False)
        self.ins_table.setShowGrid(False)
        self.ins_table.setFixedHeight(290)
        hdr = self.ins_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        tl.addWidget(self.ins_table)
        lay.addWidget(tbl_shell)
        lay.addStretch(1)
        return w

    # ── Page 6: Recovery ─────────────────────────────────────────────────
    def _build_page_recovery(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 32, 0, 28)
        lay.setSpacing(16)

        self.rec_title = QLabel(); self.rec_title.setObjectName("PageTitle")
        self.rec_sub = QLabel(); self.rec_sub.setObjectName("PageSubtitle"); self.rec_sub.setWordWrap(True)
        lay.addWidget(self.rec_title); lay.addWidget(self.rec_sub)

        card = QFrame(); card.setObjectName("SurfaceCard")
        cl = QVBoxLayout(card); cl.setContentsMargins(20, 18, 20, 18); cl.setSpacing(12)
        self.rec_file_lbl = QLabel(); self.rec_file_lbl.setObjectName("CardTitle")
        self.rec_status_lbl = QLabel(); self.rec_status_lbl.setObjectName("MonoPill")
        self.rec_prog = AnimatedProgress(); self.rec_prog.setVisible(False)
        row = QHBoxLayout(); row.setSpacing(10)
        self.btn_rec_pick = QPushButton(); self.btn_rec_pick.setObjectName("SecondaryBtn")
        self.btn_rec_pick.clicked.connect(self._pick_recovery_file)
        self.btn_rec_restore = QPushButton(); self.btn_rec_restore.setObjectName("DangerBtn")
        self.btn_rec_restore.clicked.connect(self._run_recovery)
        self.btn_rec_cancel = QPushButton(); self.btn_rec_cancel.setObjectName("GhostBtn")
        self.btn_rec_cancel.clicked.connect(self._cancel_worker); self.btn_rec_cancel.setVisible(False)
        row.addWidget(self.btn_rec_pick); row.addWidget(self.btn_rec_restore); row.addWidget(self.btn_rec_cancel); row.addStretch(1)
        cl.addWidget(self.rec_file_lbl); cl.addWidget(self.rec_status_lbl); cl.addWidget(self.rec_prog); cl.addLayout(row)
        lay.addWidget(card); lay.addStretch(1)
        return w

    # ── Native macOS Menu Bar & Keyboard Shortcuts ───────────────────────
    def _build_native_menubar(self):
        """Standard macOS top menu bar (MiMute / File / View / Window / Help)."""
        if sys.platform != "darwin":
            return
        mb = self.menuBar()
        mb.setNativeMenuBar(True)

        # App menu (macOS automatically places About & Quit under 'MiMute')
        self.menu_app = mb.addMenu("MiMute")
        self.act_about = QAction(self)
        self.act_about.setMenuRole(QAction.MenuRole.AboutRole)
        self.act_about.triggered.connect(self._show_about)
        self.act_quit = QAction(self)
        self.act_quit.setMenuRole(QAction.MenuRole.QuitRole)
        self.act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        self.act_quit.triggered.connect(self.close)
        self.menu_app.addAction(self.act_about)
        self.menu_app.addAction(self.act_quit)

        # File menu
        self.menu_file = mb.addMenu("")
        self.act_import = QAction(self)
        self.act_import.setShortcut(QKeySequence("Ctrl+O"))
        self.act_import.triggered.connect(self._import_backup)
        self.act_extract = QAction(self)
        self.act_extract.setShortcut(QKeySequence("Ctrl+Shift+E"))
        self.act_extract.triggered.connect(self._run_extract_tts)
        self.act_open_data = QAction(self)
        self.act_open_data.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self.act_open_data.triggered.connect(self._open_data_folder)
        self.menu_file.addAction(self.act_import)
        self.menu_file.addAction(self.act_extract)
        self.menu_file.addSeparator()
        self.menu_file.addAction(self.act_open_data)

        # View menu (⌘1–⌘7, ⌘L, language toggle)
        self.menu_view = mb.addMenu("")
        self.act_navs: List[QAction] = []
        for i in range(7):
            act = QAction(self)
            act.setShortcut(QKeySequence(f"Ctrl+{i + 1}"))
            act.triggered.connect(lambda _=False, idx=i: self._try_switch(idx))
            self.menu_view.addAction(act)
            self.act_navs.append(act)
        self.menu_view.addSeparator()
        self.act_toggle_log = QAction(self)
        self.act_toggle_log.setShortcut(QKeySequence("Ctrl+L"))
        self.act_toggle_log.triggered.connect(self._toggle_log)
        self.act_toggle_lang = QAction(self)
        self.act_toggle_lang.triggered.connect(self._toggle_lang)
        self.menu_view.addAction(self.act_toggle_log)
        self.menu_view.addAction(self.act_toggle_lang)

        # Window menu
        self.menu_window = mb.addMenu("")
        self.act_minimize = QAction(self)
        self.act_minimize.setShortcut(QKeySequence("Ctrl+M"))
        self.act_minimize.triggered.connect(self.showMinimized)
        self.act_close = QAction(self)
        self.act_close.setShortcut(QKeySequence("Ctrl+W"))
        self.act_close.triggered.connect(self.close)
        self.menu_window.addAction(self.act_minimize)
        self.menu_window.addAction(self.act_close)

        # Help menu
        self.menu_help = mb.addMenu("")
        self.act_welcome_tour = QAction(self)
        self.act_welcome_tour.triggered.connect(self._show_onboarding)
        self.act_adfu_guide = QAction(self)
        self.act_adfu_guide.triggered.connect(lambda: self._try_switch(PAGE_BACKUP))
        self.act_check_update = QAction(self)
        self.act_check_update.triggered.connect(lambda: self._check_updates(silent=False))
        self.act_github = QAction(self)
        self.act_github.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl("https://github.com/mikemaz-dev/MiMute"))
        )
        self.menu_help.addAction(self.act_welcome_tour)
        self.menu_help.addAction(self.act_adfu_guide)
        self.menu_help.addAction(self.act_check_update)
        self.menu_help.addAction(self.act_github)

    def _refresh_ver_popover_copy(self):
        if self._available_update is not None:
            self.ver_popover.setContent(
                self.t("ver_tip_avail_title", new=self._available_update.latest_version),
                self.t("ver_tip_avail_sub"),
                has_update=True,
            )
        else:
            self.ver_popover.setContent(
                self.t("ver_tip_ok_title"),
                self.t("ver_tip_ok_sub"),
                has_update=False,
            )

    def _on_ver_badge_hover(self, entering: bool):
        if entering:
            self._ver_hover_timer.start(110)
        else:
            self._ver_hover_timer.stop()
            self.ver_popover.scheduleHide(220)

    def _show_ver_popover(self, auto_hide_ms: int = 0):
        self._refresh_ver_popover_copy()
        self.ver_popover.showAnchored(self.ver_badge, auto_hide_ms=auto_hide_ms)

    def _open_update_dialog(self, info: UpdateInfo):
        self.ver_popover.hideImmediately()
        sheet = UpdateSheet(info, self.t, self.lang, self.modal_host)
        sheet.busy_changed.connect(lambda busy: self.modal_host.set_dismiss_on_scrim(not busy))

        def on_done(should_quit: bool):
            self.modal_host.dismiss()
            if should_quit:
                app = QApplication.instance()
                if app is not None:
                    app.quit()
            else:
                QTimer.singleShot(250, lambda: self._show_ver_popover(auto_hide_ms=4200))

        sheet.finished.connect(on_done)
        self.modal_host.present(sheet, dismiss_on_scrim=True)

    def _on_ver_badge_clicked(self):
        self.ver_popover.hideImmediately()
        if self._available_update is not None:
            self._open_update_dialog(self._available_update)
        else:
            self._check_updates(silent=False)

    def _check_updates(self, silent: bool = True):
        if self._upd_worker is not None and self._upd_worker.isRunning():
            return
        w = UpdateCheckWorker(self)
        self._upd_worker = w

        def on_found(info: Optional[UpdateInfo]):
            self._available_update = info
            self.ver_badge.setUpdateAvailable(info is not None)
            self._refresh_ver_popover_copy()
            if info is not None:
                self._append_log(
                    f"Update available: v{APP_VERSION} -> v{info.latest_version} "
                    f"(mode={info.install_mode}, asset={info.asset_name})"
                )
                self._open_update_dialog(info)
            elif not silent:
                sheet = ObsidianStatusSheet(
                    headline=self.t("upd_up_to_date_title"),
                    body=self.t("upd_up_to_date_sub"),
                    btn_text=self.t("upd_ok_btn"),
                    pill_text=f"MiMute v{APP_VERSION}",
                    kind="ok",
                    parent=self.modal_host,
                )
                sheet.closed.connect(self.modal_host.dismiss)
                self.modal_host.present(sheet, dismiss_on_scrim=True)

        def on_fail(err: str):
            if not silent:
                sheet = ObsidianStatusSheet(
                    headline=self.t("upd_check_fail_title"),
                    body=self.t("upd_check_fail", err=err),
                    btn_text=self.t("upd_ok_btn"),
                    kind="warn",
                    parent=self.modal_host,
                )
                sheet.closed.connect(self.modal_host.dismiss)
                self.modal_host.present(sheet, dismiss_on_scrim=True)

        w.found.connect(on_found)
        w.failed.connect(on_fail)
        w.start()

    def _show_about(self):
        ico_p = bundle_root() / "assets" / ("app_icon_256.png" if (bundle_root() / "assets" / "app_icon_256.png").is_file() else "app_icon.svg")
        sheet = ObsidianStatusSheet(
            headline=self.t("m_about"),
            body=self.t("about_body", ver=APP_VERSION),
            btn_text=self.t("upd_ok_btn"),
            pill_text=f"MiMute v{APP_VERSION}",
            kind="about",
            rich_text=True,
            app_icon_path=ico_p if ico_p.is_file() else None,
            parent=self.modal_host,
        )
        sheet.closed.connect(self.modal_host.dismiss)
        self.modal_host.present(sheet, dismiss_on_scrim=True)

    def _bind_shortcuts(self):
        if sys.platform != "darwin":
            for i in range(7):
                QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self).activated.connect(lambda idx=i: self._try_switch(idx))
            QShortcut(QKeySequence("Ctrl+L"), self).activated.connect(self._toggle_log)

    def keyPressEvent(self, event):
        if hasattr(self, "modal_host") and self.modal_host.is_open():
            self.modal_host.keyPressEvent(event)
            return
        if not isinstance(self.focusWidget(), QLineEdit) and self.stack.currentIndex() == PAGE_SOUND:
            if event.key() == Qt.Key.Key_Space:
                self._on_preview_preset(self.sound_opts.poweron_preset)
                event.accept()
                return
            key_map = {
                Qt.Key.Key_1: "soft_jbl",
                Qt.Key.Key_2: "warm_drop",
                Qt.Key.Key_3: "silent",
                Qt.Key.Key_4: "custom",
            }
            if event.key() in key_map:
                pid = key_map[event.key()]
                self._on_select_preset(pid)
                self._on_preview_preset(pid)
                event.accept()
                return
        super().keyPressEvent(event)

    def _try_switch(self, idx: int):
        if not self._navs[idx]._locked:
            self._switch_page(idx)

    # ── Backup Report, Profiles & Config Sync ────────────────────────────
    def _autosave(self):
        if self._suppress_autosave:
            return
        save_last_state(self.sound_opts, self.edit_cfg)
        self._saved_state_dict = load_last_state_dict()

    def _restore_sound_widgets(self):
        prev = self._suppress_autosave
        self._suppress_autosave = True
        try:
            self.sound_db_slider.setValue(self.sound_opts.poweron_db, emit=False)
            self.ev_pwroff.setMode(self.sound_opts.poweroff_mode)
            self.ev_bt.setMode(self.sound_opts.bt_conn_mode)
            self.ev_batt.setMode(self.sound_opts.batt_low_mode)
            self.toggle_quieter_batt.setChecked(is_battery_pct_quieter(self.sound_opts), animate=False, emit=False)
            tws_eq_q = all(get_voice_mode(self.sound_opts, s) == "quieter" for s in SLOTS_TWS + SLOTS_EQ_NAMES)
            self.toggle_quieter_tws.setChecked(tws_eq_q, animate=False, emit=False)
            self.toggle_digits.setChecked(self.sound_opts.keep_digits, animate=False, emit=False)
            self.toggle_beeps.setChecked(self.sound_opts.keep_beeps, animate=False, emit=False)
            self._refresh_drop_zone()
            self._refresh_event_rows()
            self._sync_slot_rows()
            self._sync_theme_selection()
        finally:
            self._suppress_autosave = prev

    def _show_onboarding(self):
        sheet = OnboardingSheet(self.lang, STRINGS, APP_VERSION, self.modal_host)

        def on_lang(new_lang: str):
            if new_lang != self.lang:
                self.lang = new_lang
                self.ui_prefs.lang = new_lang
                save_ui_prefs(self.ui_prefs)
                self.btn_lang.setText(self.lang.upper())
                self._apply_lang()
                self._poll_usb()

        def mark_done():
            if not self.ui_prefs.onboarding_done:
                self.ui_prefs.onboarding_done = True
                save_ui_prefs(self.ui_prefs)

        sheet.lang_changed.connect(on_lang)
        sheet.preview_requested.connect(lambda: self._on_preview_preset("soft_jbl"))
        sheet.finished.connect(self.modal_host.dismiss)
        self.modal_host.present(sheet, dismiss_on_scrim=True, on_close=mark_done)

    def _toggle_winter_fx(self):
        new_val = not self.ui_prefs.effective_winter_fx()
        self.ui_prefs.winter_fx = new_val
        save_ui_prefs(self.ui_prefs)
        self.winter_overlay.setFestiveEnabled(new_val)
        self._refresh_winter_btn()

    def _refresh_winter_btn(self):
        on = self.ui_prefs.effective_winter_fx()
        self.btn_winter.setIcon(render_icon("snowflake", "#C4B5FD" if on else "#52525B", 13))
        self.btn_winter.setToolTip(self.t("winter_tip_on" if on else "winter_tip_off"))
        if on:
            self.btn_winter.setStyleSheet(
                "QPushButton { background: rgba(168, 85, 247, 0.14); border: 1px solid rgba(196, 181, 253, 0.32); "
                "border-radius: 6px; padding: 0; }"
                "QPushButton:hover { background: rgba(168, 85, 247, 0.22); }"
            )
        else:
            self.btn_winter.setStyleSheet(
                "QPushButton { background: #16161C; border: 1px solid #24242E; border-radius: 6px; padding: 0; }"
                "QPushButton:hover { border-color: #343442; }"
            )

    def _refresh_themes_combo(self, select_id: Optional[str] = None):
        self._voice_themes = list_voice_themes()
        cur_id = select_id if select_id is not None else self.theme_combo.currentData()
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        self.theme_combo.addItem(self.t("themes_custom"), None)
        for th in self._voice_themes:
            self.theme_combo.addItem(th.display_name(self.lang), th.id)
        idx = 0
        if cur_id:
            found_i = self.theme_combo.findData(cur_id)
            if found_i >= 0:
                idx = found_i
        self.theme_combo.setCurrentIndex(idx)
        self.theme_combo.blockSignals(False)
        self._update_theme_meta()

    def _sync_theme_selection(self):
        active_id = detect_active_theme_id(self.sound_opts, self._voice_themes)
        self.sound_opts.active_theme_id = active_id
        self.theme_combo.blockSignals(True)
        idx = self.theme_combo.findData(active_id) if active_id else 0
        self.theme_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.theme_combo.blockSignals(False)
        self._update_theme_meta()

    def _selected_theme(self) -> Optional[VoiceTheme]:
        tid = self.theme_combo.currentData()
        if not tid:
            return None
        for th in self._voice_themes:
            if th.id == tid:
                return th
        return None

    def _update_theme_meta(self):
        th = self._selected_theme()
        if th is None:
            self.theme_desc_lbl.setText(self.t("themes_sub"))
            self.btn_theme_apply.setEnabled(False)
            self.btn_theme_del.setVisible(False)
            return
        kind = self.t("themes_builtin" if th.builtin else "themes_user")
        meta = self.t("themes_meta", n=len(th.clips), kind=kind)
        desc = th.display_description(self.lang)
        self.theme_desc_lbl.setText(f"{meta} - {desc}" if desc else meta)
        self.btn_theme_apply.setEnabled(True)
        self.btn_theme_del.setVisible(not th.builtin)

    def _on_theme_combo_changed(self, _idx: int):
        self.theme_status_lbl.setVisible(False)
        self._update_theme_meta()

    def _on_apply_theme(self):
        th = self._selected_theme()
        if th is None:
            return
        n = apply_voice_theme(self.sound_opts, th)
        self._restore_sound_widgets()
        self._autosave()
        self._invalidate_build()
        self.theme_status_lbl.setStyleSheet("font-size: 11.5px; color: #34D399;")
        self.theme_status_lbl.setText("✓ " + self.t("themes_applied", name=th.display_name(self.lang), n=n))
        self.theme_status_lbl.setVisible(True)
        self._append_log(f"Applied voice theme '{th.id}' ({n} slots)")
        self._sync_state()

    def _on_import_theme_zip(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self.t("themes_import_title"), str(Path.home()), self.t("themes_filter")
        )
        if not path:
            return
        try:
            th = import_voice_theme_zip(Path(path))
            self._refresh_themes_combo(select_id=th.id)
            self.theme_status_lbl.setStyleSheet("font-size: 11.5px; color: #34D399;")
            self.theme_status_lbl.setText("✓ " + self.t("themes_imported", name=th.display_name(self.lang), n=len(th.clips)))
            self.theme_status_lbl.setVisible(True)
            self._append_log(f"Imported voice theme '{th.id}' ({len(th.clips)} clips)")
        except Exception as exc:
            self.theme_status_lbl.setStyleSheet("font-size: 11.5px; color: #FCA5A5;")
            self.theme_status_lbl.setText(self.t("themes_err", err=exc))
            self.theme_status_lbl.setVisible(True)

    def _on_delete_theme(self):
        th = self._selected_theme()
        if th is None or th.builtin:
            return
        detach_voice_theme(self.sound_opts, th)
        if delete_user_theme(th.id):
            self._refresh_themes_combo(select_id=None)
            self._restore_sound_widgets()
            self._autosave()
            self._invalidate_build()
            self.theme_status_lbl.setStyleSheet("font-size: 11.5px; color: #A1A1AA;")
            self.theme_status_lbl.setText(self.t("themes_deleted", name=th.display_name(self.lang)))
            self.theme_status_lbl.setVisible(True)
            self._sync_state()

    def _toggle_slots_drawer(self):
        vis = not self.slots_drawer.isVisible()
        self.slots_drawer.setVisible(vis)
        self._refresh_slots_toggle_copy()

    def _refresh_slots_toggle_copy(self):
        vis = self.slots_drawer.isVisible()
        self.btn_slots_toggle.setIcon(render_icon("chevron_down" if vis else "chevron_right", "#A1A1AA", 13))
        self.btn_slots_toggle.setText("  " + self.t("s3_slots_toggle_hide" if vis else "s3_slots_toggle_show"))

    def _sync_slot_rows(self):
        pick = self.t("ev_custom_pick")
        for slot, row in self._slot_rows.items():
            mode = get_voice_mode(self.sound_opts, slot)
            aud = get_voice_audio(self.sound_opts, slot)
            row.setMode(mode)
            row.setCustomFile(aud.name if aud else None, pick)

    def _on_slot_mode_changed(self, slot: int, mode: str):
        prev_mode = get_voice_mode(self.sound_opts, slot)
        set_voice_mode(self.sound_opts, slot, mode)
        if mode == "custom" and not get_voice_audio(self.sound_opts, slot):
            if not self._pick_slot_audio(slot):
                set_voice_mode(self.sound_opts, slot, prev_mode)
        self.sound_opts.active_theme_id = None
        self._restore_sound_widgets()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _pick_slot_audio(self, slot: int) -> bool:
        filt = "Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.aiff *.aif)"
        spec = VOICE_BY_SLOT[slot]
        lbl = VOICE_LABELS[self.lang][spec.key]
        path, _ = QFileDialog.getOpenFileName(self, lbl, str(Path.home()), filt)
        if not path:
            return False
        self._on_slot_custom_audio(slot, Path(path))
        return True

    def _on_slot_custom_audio(self, slot: int, path: Path):
        set_voice_audio(self.sound_opts, slot, path)
        set_voice_mode(self.sound_opts, slot, "custom")
        self.sound_opts.active_theme_id = None
        self._restore_sound_widgets()
        self._autosave()
        self._invalidate_build()
        self._sync_state()
        self._on_preview_slot(slot)

    def _on_preview_slot(self, slot: int):
        mode = get_voice_mode(self.sound_opts, slot)
        aud = get_voice_audio(self.sound_opts, slot)
        bp = self.backup_info.path if self.backup_info else None
        try:
            wav = render_slot_preview_wav(
                slot, mode, peak_db=self.sound_opts.poweron_db, custom_audio=aud, backup_path=bp
            )
            if wav:
                self.s3_audio_err.setVisible(False)
                play_wav(wav)
        except Exception as exc:
            self.s3_audio_err.setText(self.t("s3_preview_err", err=exc))
            self.s3_audio_err.setVisible(True)

    def _on_quieter_batt_toggle(self, checked: bool):
        set_battery_pct_quieter(self.sound_opts, checked)
        self.sound_opts.active_theme_id = None
        self._sync_slot_rows()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_quieter_tws_toggle(self, checked: bool):
        set_tws_and_eq_mode(self.sound_opts, "quieter" if checked else "silent")
        self.sound_opts.active_theme_id = None
        self._sync_slot_rows()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_digits_toggle(self, checked: bool):
        set_digit_beep_flags(self.sound_opts, keep_digits=checked, keep_beeps=None)
        self.sound_opts.active_theme_id = None
        self._sync_slot_rows()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_beeps_toggle(self, checked: bool):
        set_digit_beep_flags(self.sound_opts, keep_digits=None, keep_beeps=checked)
        self.sound_opts.active_theme_id = None
        self._sync_slot_rows()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _refresh_event_rows(self):
        pick = self.t("ev_custom_pick")
        self.ev_pwroff.setCustomFile(
            self.sound_opts.poweroff_audio.name if self.sound_opts.poweroff_audio else None, pick
        )
        self.ev_bt.setCustomFile(
            self.sound_opts.bt_conn_audio.name if self.sound_opts.bt_conn_audio else None, pick
        )
        self.ev_batt.setCustomFile(
            self.sound_opts.batt_low_audio.name if self.sound_opts.batt_low_audio else None, pick
        )

    def _refresh_profiles_combo(self, select_name: Optional[str] = None):
        target = select_name if select_name is not None else self._active_profile_name
        self.prof_combo.blockSignals(True)
        self.prof_combo.clear()
        self.prof_combo.addItem(self.t("prof_current"), None)
        names = list_profiles()
        for nm in names:
            self.prof_combo.addItem(nm, nm)
        idx = 0
        if target and target in names:
            idx = names.index(target) + 1
            self._active_profile_name = target
        else:
            self._active_profile_name = None
        self.prof_combo.setCurrentIndex(idx)
        self.prof_combo.blockSignals(False)

    def _on_profile_combo_changed(self, idx: int):
        name = self.prof_combo.itemData(idx)
        self._active_profile_name = name
        if not name:
            self._sync_state()
            return
        try:
            data = load_profile_dict(name)
            base_cfg = copy.deepcopy(self.stock_cfg) if self.stock_cfg else None
            self.sound_opts, new_cfg = apply_state_dict(data, base_cfg)
            if new_cfg is not None:
                self.edit_cfg = new_cfg
            self._suppress_autosave = True
            self._restore_sound_widgets()
            self._populate_settings_widgets()
            self._suppress_autosave = False
            self._autosave()
            self._invalidate_build()
            self.prof_status_lbl.setStyleSheet("font-size: 11px; color: #34D399;")
            self.prof_status_lbl.setText(self.t("prof_loaded", name=name))
            self._append_log(f"Loaded profile: {name}")
            self._sync_state()
        except Exception as exc:
            self._suppress_autosave = False
            self._append_log(f"Profile load failed: {exc}")

    def _on_save_profile(self):
        default_name = self._active_profile_name or ""
        sheet = ObsidianInputSheet(
            title=self.t("prof_save_title"),
            prompt=self.t("prof_save_prompt"),
            default_text=default_name,
            ok_text=self.t("prof_save_btn"),
            cancel_text=self.t("upd_btn_cancel"),
            parent=self.modal_host,
        )

        def on_submit(name: str):
            self.modal_host.dismiss()
            try:
                saved = save_profile(name, self.sound_opts, self.edit_cfg)
                self._autosave()
                self._refresh_profiles_combo(select_name=saved)
                self.prof_status_lbl.setStyleSheet("font-size: 11px; color: #34D399;")
                self.prof_status_lbl.setText(self.t("prof_saved", name=saved))
                self._append_log(f"Saved profile: {saved}")
                self._sync_state()
            except Exception as exc:
                self._append_log(f"Save profile failed: {exc}")

        sheet.submitted.connect(on_submit)
        sheet.cancelled.connect(self.modal_host.dismiss)
        self.modal_host.present(sheet, dismiss_on_scrim=True)

    def _on_delete_profile(self):
        name = self._active_profile_name
        if not name:
            return
        delete_profile(name)
        self._active_profile_name = None
        self._refresh_profiles_combo(select_name=None)
        self.prof_status_lbl.setStyleSheet("font-size: 11px; color: #A1A1AA;")
        self.prof_status_lbl.setText(self.t("prof_deleted", name=name))
        self._append_log(f"Deleted profile: {name}")
        self._sync_state()

    def _load_backup_report(self, path: Path):
        try:
            rep = inspect_firmware_details(path)
        except Exception as exc:
            self._append_log(f"Inspector warning: {exc}")
            return
        self.fw_report = rep
        self.stock_cfg = copy.deepcopy(rep.config) if rep.config else None
        self.edit_cfg = copy.deepcopy(rep.config) if rep.config else None
        if self.edit_cfg is not None and self._saved_state_dict:
            _, restored_cfg = apply_state_dict(self._saved_state_dict, self.edit_cfg)
            self.edit_cfg = restored_cfg
        prev = self._suppress_autosave
        self._suppress_autosave = True
        self._populate_settings_widgets()
        self._populate_inspector()
        self._suppress_autosave = prev

    def _populate_settings_widgets(self):
        cfg = self.edit_cfg
        if not cfg:
            self.cfg_unavail_lbl.setVisible(True)
            self.cfg_body.setVisible(False)
            return
        self.cfg_unavail_lbl.setVisible(False)
        self.cfg_body.setVisible(True)

        self.inp_bt_name.blockSignals(True)
        self.inp_bt_name.setMaxLength(cfg.bt_name_max_len)
        self.inp_bt_name.setText(cfg.bt_name)
        self.inp_bt_name.blockSignals(False)
        self.cfg_bt_cnt.setText(f"{len(cfg.bt_name)} / {cfg.bt_name_max_len}")
        self.cfg_bt_err.setVisible(False)

        self.sl_idle.setValue(cfg.idle_poweroff_min, emit=False)
        self.sl_wait.setValue(cfg.bt_waitpair_min, emit=False)
        self.sl_defvol.setValue(cfg.default_volume, emit=False)
        self.chk_rstvol.setChecked(cfg.reset_volume_on_boot, animate=False, emit=False)
        self.sl_maxvol.setValue(cfg.max_volume_poweron, emit=False)
        self.sl_minvol.setValue(cfg.min_volume_poweron, emit=False)
        self.lim_card.setVisible(cfg.has_vol_grades)
        if cfg.has_vol_grades:
            self.lim_chips.setValue(cfg.max_volume_ceiling_pct)
        has_eq = bool(cfg.eq_bands)
        self.eq_inner.setVisible(has_eq)
        self.cfg_eq_unavail.setVisible(not has_eq)
        self.btn_eq_reset_bank.setVisible(has_eq)
        if has_eq:
            if self._active_eq_group not in cfg.eq_bands:
                self._active_eq_group = next(iter(cfg.eq_bands.keys()))
            self.eq_bank_chips.setValue(self._active_eq_group)
            self._rebuild_eq_band_sliders()
        self._refresh_bt_vram_note()

    def _on_vol_ceiling_changed(self, pct):
        if not self.edit_cfg:
            return
        self.edit_cfg.max_volume_ceiling_pct = int(pct)
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_eq_bank_changed(self, group):
        self._active_eq_group = str(group)
        self._rebuild_eq_band_sliders()

    def _on_apply_eq_preset(self, preset_key: str):
        if not self.stock_cfg or not self.edit_cfg:
            return
        apply_eq_preset(self.stock_cfg, self.edit_cfg, self._active_eq_group, preset_key)
        self._rebuild_eq_band_sliders()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_eq_reset_bank(self):
        self._on_apply_eq_preset("stock")

    def _rebuild_eq_band_sliders(self):
        while self.eq_bands_lay.count():
            item = self.eq_bands_lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._eq_band_sliders.clear()
        if not self.edit_cfg or self._active_eq_group not in self.edit_cfg.eq_bands:
            self.eq_warn_lbl.setVisible(False)
            return
        bands = self.edit_cfg.eq_bands[self._active_eq_group]
        stock_bands = self.stock_cfg.eq_bands.get(self._active_eq_group, {}) if self.stock_cfg else {}
        for cid, band in sorted(bands.items(), key=lambda kv: kv[1].cutoff_hz):
            hz_lbl = f"{band.cutoff_hz / 1000:.1f} kHz" if band.cutoff_hz >= 1000 else f"{band.cutoff_hz} Hz"
            ftype_lbl = "Low-Shelf" if band.filter_type == EQ_FILTER_LOWSHELF else (
                "High-Shelf" if band.filter_type == EQ_FILTER_HIGHSHELF else "Peak"
            )
            sb = stock_bands.get(cid)
            stock_s = f" (stock {sb.gain_tenths / 10:+.1f})" if sb else ""
            # Slider operates in 0.5 dB steps (-48 .. +36 -> -24.0 .. +18.0 dB)
            lo_step = EQ_GAIN_MIN_TENTHS // EQ_GAIN_STEP_TENTHS
            hi_step = EQ_GAIN_MAX_TENTHS // EQ_GAIN_STEP_TENTHS
            cur_step = int(round(band.gain_tenths / EQ_GAIN_STEP_TENTHS))
            sl = SliderRow(
                lo_step, hi_step, cur_step,
                fmt=lambda v: f"{(v * EQ_GAIN_STEP_TENTHS) / 10:+.1f} dB",
            )
            sl.setTitle(f"{hz_lbl}  •  {ftype_lbl}{stock_s}")
            sl.valueChanged.connect(lambda v, c=cid: self._on_eq_band_changed(c, v))
            self.eq_bands_lay.addWidget(sl)
            self._eq_band_sliders[cid] = sl
        self._update_eq_curve()

    def _on_eq_band_changed(self, cid: int, step_val: int):
        if not self.edit_cfg or self._active_eq_group not in self.edit_cfg.eq_bands:
            return
        band = self.edit_cfg.eq_bands[self._active_eq_group].get(cid)
        if band is None:
            return
        band.gain_tenths = int(step_val) * EQ_GAIN_STEP_TENTHS
        self._update_eq_curve()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _update_eq_curve(self):
        if not self.edit_cfg or self._active_eq_group not in self.edit_cfg.eq_bands:
            self.eq_warn_lbl.setVisible(False)
            self.eq_custom_pill.setVisible(False)
            return
        ebands = self.edit_cfg.eq_bands[self._active_eq_group]
        sbands = self.stock_cfg.eq_bands.get(self._active_eq_group, {}) if self.stock_cfg else {}
        s_pts = [(b.cutoff_hz, b.gain_tenths / 10.0) for b in sbands.values()]
        e_pts = [(b.cutoff_hz, b.gain_tenths / 10.0) for b in ebands.values()]
        self.eq_curve.setCurves(s_pts, e_pts)
        over = any(b.gain_tenths > EQ_GAIN_RECOMMENDED_MAX_TENTHS for b in ebands.values())
        self.eq_warn_lbl.setVisible(over)
        self._refresh_eq_preset_highlight()

    def _refresh_eq_preset_highlight(self):
        matched = detect_eq_preset(self.stock_cfg, self.edit_cfg, self._active_eq_group)
        for pkey, btn in self.eq_preset_btns.items():
            is_act = (pkey == matched)
            if btn.property("active") != is_act:
                btn.setProperty("active", is_act)
                btn.style().unpolish(btn)
                btn.style().polish(btn)
        self.eq_custom_pill.setVisible(matched is None and self.edit_cfg is not None)

    def _refresh_bt_vram_note(self):
        if self.fw_report and self.fw_report.bt_name_patch_supported:
            self.cfg_bt_vram_note.setStyleSheet(
                "background: rgba(52, 211, 153, 0.06); border: 1px solid rgba(52, 211, 153, 0.24); "
                "border-radius: 8px; padding: 8px 10px; color: #6EE7B7; font-size: 11.5px;"
            )
            self.cfg_bt_vram_note.setText(self.t("cfg_bt_vram_ok", fw=self.fw_report.info.fw_version))
        else:
            self.cfg_bt_vram_note.setStyleSheet(
                "background: rgba(251, 191, 36, 0.06); border: 1px solid rgba(251, 191, 36, 0.22); "
                "border-radius: 8px; padding: 8px 10px; color: #FCD34D; font-size: 11.5px;"
            )
            self.cfg_bt_vram_note.setText(self.t("cfg_bt_vram_note"))

    def _populate_inspector(self):
        rep = self.fw_report
        if not rep:
            return
        cfg = rep.config
        u_min = "мин" if self.lang == "ru" else "min"
        u_kb = "КБ" if self.lang == "ru" else "KiB"
        self.tile_fw.setData(self.t("ins_k_fw"), f"v{rep.info.fw_version}")
        self.tile_sdk.setData(self.t("ins_k_sdk"), f"v{rep.info.sdk_version}  •  {rep.info.size // 1024} {u_kb}")
        self.tile_bt.setData(self.t("ins_k_bt"), cfg.bt_name if cfg else "—")
        timers_s = f"{cfg.idle_poweroff_min} / {cfg.bt_waitpair_min} {u_min}" if cfg else "—"
        self.tile_timers.setData(self.t("ins_k_timers"), timers_s)
        vol_s = f"{cfg.default_volume} / {cfg.max_volume_poweron} (0–31)" if cfg else "—"
        self.tile_vol.setData(self.t("ins_k_vol"), vol_s)
        tts_txt = self.t("ins_tts_patched" if rep.is_already_patched else "ins_tts_stock", n=rep.tts_active_slots)
        self.tile_tts.setData(self.t("ins_k_tts"), tts_txt, "#C084FC" if rep.is_already_patched else "#6EE7B7")

        self.ins_files_hdr.setText(self.t("ins_files_hdr", n=len(rep.files)))
        self.ins_table.setRowCount(len(rep.files))
        for row, fe in enumerate(rep.files):
            hi = fe.name in ("TTS_RC.LIB", "CONFIG.BIN", "COMMON.DRV")
            it_name = QTableWidgetItem(fe.name)
            it_off = QTableWidgetItem(f"0x{fe.offset:05X}")
            sz_txt = f"{fe.length / 1024:.1f} KiB" if fe.length >= 1024 else f"{fe.length} B"
            it_sz = QTableWidgetItem(sz_txt)
            it_ok = QTableWidgetItem("✓ OK" if fe.ok else "✕ ERR")
            if hi:
                it_name.setForeground(QColor("#D8B4FE"))
            it_off.setForeground(QColor("#71717A"))
            it_sz.setForeground(QColor("#A1A1AA"))
            it_ok.setForeground(QColor("#34D399" if fe.ok else "#F87171"))
            self.ins_table.setItem(row, 0, it_name)
            self.ins_table.setItem(row, 1, it_off)
            self.ins_table.setItem(row, 2, it_sz)
            self.ins_table.setItem(row, 3, it_ok)

    def _count_cfg_changes(self) -> int:
        if not self.stock_cfg or not self.edit_cfg:
            return 0
        s, e = self.stock_cfg, self.edit_cfg
        return sum([
            e.bt_name.strip() != s.bt_name,
            e.idle_poweroff_min != s.idle_poweroff_min,
            e.bt_waitpair_min != s.bt_waitpair_min,
            e.default_volume != s.default_volume,
            e.reset_volume_on_boot != s.reset_volume_on_boot,
            e.min_volume_poweron != s.min_volume_poweron,
            e.max_volume_poweron != s.max_volume_poweron,
            e.max_volume_ceiling_pct != s.max_volume_ceiling_pct,
        ]) + count_eq_changes(s, e)

    def _invalidate_build(self):
        self.patched_info = None
        self.build_summary = []
        self.s3_built_lbl.setText("")
        self.cfg_err_lbl.setText("")

    # ── Localization & State Sync ────────────────────────────────────────
    def _toggle_lang(self):
        self.lang = "en" if self.lang == "ru" else "ru"
        self.ui_prefs.lang = self.lang
        save_ui_prefs(self.ui_prefs)
        self.btn_lang.setText(self.lang.upper())
        self._apply_lang()
        self._poll_usb()

    def _apply_lang(self):
        self.nav_home.setTitle(self.t("nav_home"))
        self.nav_backup.setTitle(self.t("nav_backup"))
        self.nav_sound.setTitle(self.t("nav_sound"))
        self.nav_settings.setTitle(self.t("nav_settings"))
        self.nav_flash.setTitle(self.t("nav_flash"))
        self.nav_inspector.setTitle(self.t("nav_inspector"))
        self.nav_recovery.setTitle(self.t("nav_recovery"))
        self.btn_open_data.setText(" " + self.t("open_folder"))
        self.btn_support.setText(" " + self.t("support_btn"))
        self.btn_support.setToolTip(self.t("support_tip"))
        self._refresh_winter_btn()
        self.btn_log_toggle.setText(" " + self.t("log_btn") + "  ⌘L")
        self.btn_log_copy.setText(self.t("log_copy"))
        self._hint_play_lbl.setText(self.t("hint_play"))
        self._hint_nav_lbl.setText(self.t("hint_nav"))

        # Home
        self.home_hero.setText(self.t("home_hero"))
        self.home_sub.setText(self.t("home_sub"))
        self.card_backup.setCopy(self.t("c_backup_title"), self.t("c_backup_desc"))
        self.card_sound.setCopy(self.t("c_sound_title"), self.t("c_sound_desc"))
        self.card_settings.setCopy(self.t("c_settings_title"), self.t("c_settings_desc"))
        self.btn_home_sdk.setText(self.t("bar_sdk_btn"))
        self.btn_home_flash.setText(self.t("nav_flash") + " →")
        self.btn_home_rec.setText(self.t("nav_recovery"))
        self.home_status_hdr.setText(self.t("home_status_hdr"))
        self.row_st_sdk_lbl.setText(self.t("st_sdk"))
        self.row_st_bak_lbl.setText(self.t("st_backup"))
        self.row_st_cfg_lbl.setText(self.t("st_cfg"))
        self.row_st_bld_lbl.setText(self.t("st_build"))

        # Backup
        self.s2_title.setText(self.t("s2_title"))
        self.s2_sub.setText(self.t("s2_sub"))
        self.s2_adfu_title.setText(self.t("s2_adfu_title"))
        self.s2_adfu_steps.setText(self.t("s2_adfu_steps"))
        self.s2_storage_title.setText(self.t("s2_storage_title"))
        self.s2_storage_desc.setText(self.t("s2_storage_desc"))
        self.btn_switch_adfu.setText(self.t("s2_btn_switch_adfu"))
        self.s2_label_lbl.setText(self.t("s2_label_lbl"))
        self.inp_backup_label.setPlaceholderText(self.t("s2_label_ph"))
        self.btn_dump.setText(self.t("s2_btn_dump"))
        self.btn_dump_cancel.setText(self.t("s2_btn_cancel"))
        self.btn_import_backup.setText(self.t("s2_btn_import"))
        self.btn_s2_next.setText(self.t("s2_btn_next"))

        # Sound & Profiles
        self.s3_title.setText(self.t("s3_title"))
        self.s3_sub.setText(self.t("s3_sub"))
        self.prof_lbl.setText(self.t("prof_label"))
        self.prof_status_lbl.setStyleSheet("font-size: 11px; color: #71717A;")
        self.prof_status_lbl.setText(self.t("prof_autosave"))
        self.btn_prof_save.setText(self.t("prof_save_btn"))
        self.btn_prof_del.setText(self.t("prof_del_btn"))
        self._refresh_profiles_combo()
        self.s3_sec_poweron.setText(self.t("s3_sec_poweron"))
        self.preset_cards["soft_jbl"].setCopy(self.t("p_jbl_name"), self.t("p_jbl_badge"), self.t("p_jbl_desc"), "purple")
        self.preset_cards["warm_drop"].setCopy(self.t("p_drop_name"), self.t("p_drop_badge"), self.t("p_drop_desc"), "neutral")
        self.preset_cards["silent"].setCopy(self.t("p_silent_name"), self.t("p_silent_badge"), self.t("p_silent_desc"), "green")
        self.preset_cards["custom"].setCopy(self.t("p_custom_name"), self.t("p_custom_badge"), self.t("p_custom_desc"), "neutral")
        self.sound_db_slider.setTitle(self.t("s3_vol_title"))
        if self.sound_db_slider.chips_bar:
            self.sound_db_slider.chips_bar.setLabels([self.t("s3_vol_night"), self.t("s3_vol_opt"), self.t("s3_vol_day")])
        self.btn_test_db.setText(" " + self.t("s3_vol_test"))
        self._refresh_drop_zone()

        self.s3_sec_themes.setText(self.t("themes_hdr"))
        self.btn_theme_apply.setText(self.t("themes_apply_btn"))
        self.btn_theme_import.setText(self.t("themes_import_btn"))
        self.btn_theme_del.setText(self.t("themes_del_btn"))
        self._refresh_themes_combo()

        self.s3_sec_events.setText(self.t("s3_sec_events"))
        self.ev_pwroff.setCopy(self.t("ev_pwroff"), self.t("ev_silent"), self.t("ev_soft_off"), self.t("ev_custom"))
        self.ev_bt.setCopy(self.t("ev_bt"), self.t("ev_silent"), self.t("ev_soft_bt"), self.t("ev_custom"))
        self.ev_batt.setCopy(self.t("ev_batt"), self.t("ev_silent"), self.t("ev_soft_batt"), self.t("ev_custom"))
        self._refresh_event_rows()
        self.toggle_quieter_batt.setText(self.t("s3_quieter_batt"))
        self.toggle_quieter_tws.setText(self.t("s3_quieter_tws"))
        self.toggle_digits.setText(self.t("s3_keep_digits"))
        self.toggle_beeps.setText(self.t("s3_keep_beeps"))
        self._refresh_slots_toggle_copy()
        self.s3_slots_hint.setText(self.t("s3_slots_hint"))
        for gid, ru_t, en_t in VOICE_GROUPS:
            if gid in self._slot_group_headers:
                self._slot_group_headers[gid].setText(ru_t if self.lang == "ru" else en_t)
        mode_lbls = {
            "silent": self.t("slot_mode_silent"),
            "quieter": self.t("slot_mode_quieter"),
            "soft": self.t("slot_mode_soft"),
            "stock": self.t("slot_mode_stock"),
            "custom": self.t("slot_mode_custom"),
        }
        for spec in VOICE_SLOTS:
            if spec.slot in self._slot_rows:
                self._slot_rows[spec.slot].setCopy(VOICE_LABELS[self.lang][spec.key], mode_lbls)
        self._sync_slot_rows()
        self.btn_to_settings.setText(self.t("s3_btn_settings"))
        self.btn_build.setText(self.t("s3_btn_build"))

        # Settings
        self.cfg_title.setText(self.t("cfg_title"))
        self.cfg_sub.setText(self.t("cfg_sub"))
        self.cfg_unavail_lbl.setText(self.t("cfg_unavailable"))
        max_len = self.edit_cfg.bt_name_max_len if self.edit_cfg else 26
        self.cfg_bt_hdr.setText(self.t("cfg_bt_hdr"))
        self.cfg_bt_desc.setText(self.t("cfg_bt_desc", max=max_len))
        self.inp_bt_name.setPlaceholderText(self.t("cfg_bt_placeholder"))
        self.cfg_bt_err.setText(self.t("cfg_bt_ascii_err"))
        self._refresh_bt_vram_note()
        self.cfg_timer_hdr.setText(self.t("cfg_timer_hdr"))
        self.cfg_timer_desc.setText(self.t("cfg_timer_desc"))
        self.sl_idle.setTitle(self.t("cfg_idle_lbl"))
        self.sl_wait.setTitle(self.t("cfg_wait_lbl"))
        m_unit = "мин" if self.lang == "ru" else "min"
        chip_lbls = [f"9 {m_unit}", f"30 {m_unit}", f"60 {m_unit}", f"120 {m_unit}"]
        if self.sl_idle.chips_bar:
            self.sl_idle.chips_bar.setLabels(chip_lbls)
        if self.sl_wait.chips_bar:
            self.sl_wait.chips_bar.setLabels(chip_lbls)
        self.sl_idle.setFormatter(lambda v: self.t("cfg_min_unit", v=v))
        self.sl_wait.setFormatter(lambda v: self.t("cfg_min_unit", v=v))

        self.cfg_vol_hdr.setText(self.t("cfg_vol_hdr"))
        self.cfg_vol_desc.setText(self.t("cfg_vol_desc"))
        vol_fmt = lambda v: self.t("cfg_vol_unit", v=v, pct=round(v * 100 / 31))
        self.sl_defvol.setTitle(self.t("cfg_defvol_lbl")); self.sl_defvol.setFormatter(vol_fmt)
        self.chk_rstvol.setText(self.t("cfg_rstvol_lbl"))
        self.sl_maxvol.setTitle(self.t("cfg_maxvol_lbl")); self.sl_maxvol.setFormatter(vol_fmt)
        self.sl_minvol.setTitle(self.t("cfg_minvol_lbl")); self.sl_minvol.setFormatter(vol_fmt)
        self.cfg_lim_hdr.setText(self.t("cfg_lim_hdr"))
        self.cfg_lim_desc.setText(self.t("cfg_lim_desc"))
        self.lim_chips.setLabels([self.t(f"cfg_lim_{p}") for p in VOL_CEILING_CHOICES])
        self.cfg_eq_hdr.setText(self.t("cfg_eq_hdr"))
        self.cfg_eq_desc.setText(self.t("cfg_eq_desc"))
        self.cfg_eq_unavail.setText(self.t("cfg_eq_unavail"))
        self.eq_bank_chips.setLabels([self.t("cfg_eq_mode_normal"), self.t("cfg_eq_mode_bass")])
        self.eq_preset_btns["stock"].setText(self.t("cfg_eq_preset_stock"))
        self.eq_preset_btns["deeper_bass"].setText(self.t("cfg_eq_preset_bass"))
        self.eq_preset_btns["warm"].setText(self.t("cfg_eq_preset_warm"))
        self.eq_preset_btns["clear_vocals"].setText(self.t("cfg_eq_preset_vocal"))
        self.eq_custom_pill.setText(self.t("cfg_eq_preset_custom"))
        self._refresh_eq_preset_highlight()
        self.btn_eq_reset_bank.setText(self.t("cfg_eq_reset_bank"))
        self.eq_warn_lbl.setText(self.t("cfg_eq_warn_clip"))
        self.btn_cfg_reset.setText(self.t("cfg_btn_reset"))
        self.btn_cfg_build.setText(self.t("cfg_btn_build"))

        # Flash
        self.s4_title.setText(self.t("s4_title"))
        self.s4_sub.setText(self.t("s4_sub"))
        self.s4_diff_title.setText(self.t("s4_diff_title"))
        self.s4_dry_title.setText(self.t("s4_dry_title"))
        self.s4_dry_desc.setText(self.t("s4_dry_desc"))
        self.btn_dry_run.setText(self.t("s4_btn_dry"))
        self.btn_dry_cancel.setText(self.t("s2_btn_cancel"))
        self.s4_write_title.setText(self.t("s4_write_title"))
        self.s4_reset_tip.setText(self.t("s4_reset_tip"))
        self.chk_battery.setText(self.t("s4_chk_battery"))
        self.chk_cable.setText(self.t("s4_chk_cable"))
        self.btn_flash.setText(self.t("s4_btn_flash"))
        self.btn_flash_cancel.setText(self.t("s2_btn_cancel"))

        # Inspector
        self.ins_title.setText(self.t("ins_title"))
        self.ins_sub.setText(self.t("ins_sub"))
        self.ins_passport_hdr.setText(self.t("ins_passport"))
        self.ins_ext_title.setText(self.t("ins_ext_title"))
        self.ins_ext_desc.setText(self.t("ins_ext_desc"))
        self.btn_extract_tts.setText(self.t("ins_btn_extract"))
        self.ins_table.setHorizontalHeaderLabels([
            self.t("ins_col_name"), self.t("ins_col_off"),
            self.t("ins_col_size"), self.t("ins_col_ck"),
        ])
        self._populate_inspector()

        # Recovery
        self.rec_title.setText(self.t("rec_title"))
        self.rec_sub.setText(self.t("rec_sub"))
        self.rec_file_lbl.setText(self.t("rec_file_lbl"))
        self.btn_rec_pick.setText(self.t("rec_btn_pick"))
        self._refresh_ver_popover_copy()
        self.btn_rec_restore.setText(self.t("rec_btn_restore"))
        self.btn_rec_cancel.setText(self.t("s2_btn_cancel"))

        # Native macOS menu bar localization
        if sys.platform == "darwin" and hasattr(self, "menu_file"):
            self.act_about.setText(self.t("m_about"))
            self.act_quit.setText(self.t("m_quit"))
            self.menu_file.setTitle(self.t("m_file"))
            self.act_import.setText(self.t("m_import"))
            self.act_extract.setText(self.t("m_extract"))
            self.act_open_data.setText(self.t("m_open_data"))
            self.menu_view.setTitle(self.t("m_view"))
            for act, key in zip(self.act_navs, ("nav_home", "nav_backup", "nav_sound", "nav_settings", "nav_flash", "nav_inspector", "nav_recovery")):
                act.setText(self.t(key))
            self.act_toggle_log.setText(self.t("m_toggle_log"))
            self.act_toggle_lang.setText(self.t("m_toggle_lang"))
            self.menu_window.setTitle(self.t("m_window"))
            self.act_minimize.setText(self.t("m_minimize"))
            self.act_close.setText(self.t("m_close"))
            self.menu_help.setTitle(self.t("m_help"))
            self.act_welcome_tour.setText(self.t("m_welcome_tour"))
            self.act_adfu_guide.setText(self.t("m_adfu_guide"))
            self.act_check_update.setText(self.t("m_check_update"))
            self.act_github.setText(self.t("m_github"))
        self._poll_usb()
        self._sync_state()

    def _refresh_drop_zone(self):
        if self.sound_opts.custom_audio and self.sound_opts.custom_audio.is_file():
            self.drop_zone.setText(self.t("s3_drop_loaded", name=self.sound_opts.custom_audio.name), loaded=True)
        else:
            self.drop_zone.setText(self.t("s3_drop_hint"), loaded=False)

    def _sync_state(self):
        busy = self.worker is not None and self.worker.isRunning()
        cur = self.stack.currentIndex()
        has_bak = self.backup_info is not None
        cfg_mods = self._count_cfg_changes()

        self.nav_home.setState(active=(cur == PAGE_HOME), done=False, locked=False)
        self.nav_backup.setState(active=(cur == PAGE_BACKUP), done=has_bak, locked=not self.sdk_ok)
        self.nav_sound.setState(active=(cur == PAGE_SOUND), done=(self.patched_info is not None), locked=not has_bak)
        self.nav_settings.setState(active=(cur == PAGE_SETTINGS), done=(cfg_mods > 0), locked=not has_bak)
        self.nav_flash.setState(active=(cur == PAGE_FLASH), done=False, locked=(self.patched_info is None))
        self.nav_inspector.setState(active=(cur == PAGE_INSPECTOR), done=False, locked=not has_bak)
        self.nav_recovery.setState(active=(cur == PAGE_RECOVERY), done=False, locked=not self.sdk_ok)

        on_sound = (cur == PAGE_SOUND)
        self._hint_play_lbl.setVisible(on_sound)
        self._key_space.setVisible(on_sound)

        if sys.platform == "darwin" and hasattr(self, "act_navs"):
            for act, nav in zip(self.act_navs, self._navs):
                act.setEnabled(not nav._locked)
            self.act_import.setEnabled(not busy)
            self.act_extract.setEnabled(has_bak and not busy)

        self._dot_sdk.setColor("#34D399" if self.sdk_ok else "#3F3F46")
        self._dot_bak.setColor("#34D399" if has_bak else "#3F3F46")

        self.card_backup.setLocked(not self.sdk_ok, done=has_bak)
        self.card_sound.setLocked(not has_bak, done=(self.patched_info is not None))
        self.card_settings.setLocked(not has_bak, done=(cfg_mods > 0))

        if self.sdk_ok:
            self.home_bar_ico.setPixmap(render_pixmap("bolt", "#C084FC" if self.patched_info else "#A1A1AA", 16))
            self.home_bar_title.setText(self.t("bar_flash_title"))
            self.home_bar_desc.setText(self.t("bar_flash_desc"))
            self.btn_home_sdk.setVisible(False)
            self.btn_home_flash.setVisible(True)
            self.btn_home_flash.setEnabled(self.patched_info is not None and not busy)
            self.btn_home_rec.setVisible(True)
        else:
            self.home_bar_ico.setPixmap(render_pixmap("download", "#C084FC", 16))
            self.home_bar_title.setText(self.t("bar_sdk_title"))
            self.home_bar_desc.setText(self.t("bar_sdk_desc"))
            self.btn_home_sdk.setVisible(True)
            self.btn_home_sdk.setEnabled(not busy)
            self.btn_home_flash.setVisible(False)
            self.btn_home_rec.setVisible(False)

        # Home status rows
        self.row_st_sdk_dot.setColor("#34D399" if self.sdk_ok else "#FBBF24")
        self.row_st_sdk_val.setText(self.t("st_sdk_ok") if self.sdk_ok else self.t("st_sdk_wait"))

        if self.backup_info:
            self.row_st_bak_dot.setColor("#34D399")
            self.row_st_bak_val.setText(self.t("st_backup_ok", fw=self.backup_info.fw_version, files=self.backup_info.file_count))
        else:
            self.row_st_bak_dot.setColor("#3F3F46")
            self.row_st_bak_val.setText(self.t("st_backup_wait"))

        if self.edit_cfg:
            if cfg_mods > 0:
                self.row_st_cfg_dot.setColor("#A855F7")
                self.row_st_cfg_val.setText(self.t("st_cfg_mod", n=cfg_mods, bt=self.edit_cfg.bt_name, idle=self.edit_cfg.idle_poweroff_min))
            else:
                self.row_st_cfg_dot.setColor("#34D399")
                self.row_st_cfg_val.setText(self.t("st_cfg_stock", bt=self.edit_cfg.bt_name, idle=self.edit_cfg.idle_poweroff_min))
        else:
            self.row_st_cfg_dot.setColor("#3F3F46")
            self.row_st_cfg_val.setText(self.t("st_cfg_wait"))

        if self.patched_info:
            self.row_st_bld_dot.setColor("#34D399")
            short_sum = f"{self.sound_opts.poweron_preset} ({len(self.build_summary)} изм.)" if self.lang == "ru" else f"{self.sound_opts.poweron_preset} ({len(self.build_summary)} changes)"
            self.row_st_bld_val.setText(self.t("st_build_ok", summary=short_sum))
        else:
            self.row_st_bld_dot.setColor("#3F3F46")
            self.row_st_bld_val.setText(self.t("st_build_wait"))

        # Backup page
        if self.backup_info:
            if self.backup_info.is_patched:
                self.s2_dot.setColor("#FBBF24")
                self.s2_status_lbl.setText(self.t("s2_backup_patched_ok", fw=self.backup_info.fw_version, files=self.backup_info.file_count))
                self.s2_patched_warn.setText(self.t("s2_patched_warn"))
                self.s2_patched_warn.setVisible(True)
            else:
                self.s2_dot.setColor("#34D399")
                self.s2_status_lbl.setText(self.t("s2_backup_ok", fw=self.backup_info.fw_version, files=self.backup_info.file_count))
                self.s2_patched_warn.setVisible(False)
            self.s2_hash_lbl.setText(f"{self.backup_info.path.name}  •  SHA-256: {self.backup_info.sha256[:20]}…")
            self.s2_hash_lbl.setVisible(True)
            self.btn_s2_next.setVisible(True)
        else:
            self.s2_dot.setColor("#FBBF24")
            self.s2_status_lbl.setText(self.t("s2_backup_none"))
            self.s2_hash_lbl.setVisible(False)
            self.s2_patched_warn.setVisible(False)
            self.btn_s2_next.setVisible(False)
        self.btn_dump.setEnabled(self.sdk_ok and not busy)
        self.btn_import_backup.setEnabled(not busy)
        self.btn_switch_adfu.setEnabled(not busy)

        # Sound page
        for pid, card in self.preset_cards.items():
            card.setSelected(pid == self.sound_opts.poweron_preset)
        any_active_ev = any(get_voice_mode(self.sound_opts, s.slot) != "silent" for s in VOICE_SLOTS)
        self.vol_card.setVisible(self.sound_opts.poweron_preset != "silent" or any_active_ev)
        self.drop_zone.setVisible(self.sound_opts.poweron_preset == "custom")
        self.btn_prof_del.setEnabled(self._active_profile_name is not None and not busy)
        self.btn_build.setEnabled(has_bak and not busy)

        # Settings page
        bt_ok = self._is_bt_name_valid()
        self.btn_cfg_build.setEnabled(has_bak and bt_ok and not busy)
        self.btn_cfg_reset.setEnabled(cfg_mods > 0 and not busy)

        # Flash page
        if self.patched_info and self.build_summary:
            lines = [f"• {s}" for s in self.build_summary]
            lines.append(f"SHA-256: {self.patched_info.sha256[:24]}…")
            self.s4_diff_body.setText("\n".join(lines))
            self.diff_card.setVisible(True)
        else:
            self.diff_card.setVisible(False)
        self.btn_dry_run.setEnabled(self.patched_info is not None and not busy)
        self.btn_flash.setEnabled(
            self.patched_info is not None
            and self.chk_battery.isChecked()
            and self.chk_cable.isChecked()
            and not busy
        )

        # Inspector
        self.btn_extract_tts.setEnabled(has_bak and not busy)

        # Recovery
        if self.recovery_info:
            self.rec_status_lbl.setText(self.t("rec_valid", fw=self.recovery_info.fw_version, sha=self.recovery_info.sha256[:16]))
            self.btn_rec_restore.setEnabled(self.sdk_ok and not busy)
        else:
            self.rec_status_lbl.setText(self.t("rec_no_file"))
            self.btn_rec_restore.setEnabled(False)

    def _switch_page(self, idx: int, smooth: bool = True):
        stop_preview()
        if smooth:
            self.stack.setCurrentIndexSmooth(idx)
        else:
            self.stack.setCurrentIndex(idx)
        self._sync_state()

    def _poll_usb(self):
        if self.worker is not None and self.worker.isRunning():
            return
        st = probe_usb_state()
        if st == "adfu":
            self.footer_adfu_dot.setColor("#34D399", pulsing=True)
            self._dot_adfu.setColor("#34D399", pulsing=True)
            self.footer_adfu_lbl.setText(self.t("usb_adfu"))
            self.footer_adfu_lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #6EE7B7;")
            self.s2_storage_banner.setVisible(False)
        elif st == "storage":
            self.footer_adfu_dot.setColor("#FBBF24", pulsing=True)
            self._dot_adfu.setColor("#FBBF24", pulsing=True)
            self.footer_adfu_lbl.setText(self.t("usb_storage"))
            self.footer_adfu_lbl.setStyleSheet("font-size: 12px; font-weight: 500; color: #FCD34D;")
            self.s2_storage_banner.setVisible(True)
        else:
            self.footer_adfu_dot.setColor("#3F3F46", pulsing=False)
            self._dot_adfu.setColor("#3F3F46", pulsing=False)
            self.footer_adfu_lbl.setText(self.t("usb_disconnected"))
            self.footer_adfu_lbl.setStyleSheet("font-size: 12px; color: #71717A;")
            self.s2_storage_banner.setVisible(False)

    def _append_log(self, msg: str):
        self.log_view.appendPlainText(f"[{time.strftime('%H:%M:%S')}] {msg}")

    def _toggle_log(self):
        self.log_panel.setVisible(not self.log_panel.isVisible())

    def _copy_log(self):
        QGuiApplication.clipboard().setText(self.log_view.toPlainText())
        self.btn_log_copy.setText(self.t("log_copied"))
        QTimer.singleShot(1400, lambda: self.btn_log_copy.setText(self.t("log_copy")))

    def _open_folder(self, path: Path):
        d = str(path)
        if sys.platform == "darwin": subprocess.Popen(["open", d])
        elif sys.platform == "win32": os.startfile(d)  # type: ignore
        else: subprocess.Popen(["xdg-open", d])

    def _open_data_folder(self):
        self._open_folder(app_data_dir())

    def _cancel_worker(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self._append_log("Cancelling…")

    def _start_worker(self, fn, on_prog, on_done, on_err):
        self.worker = TaskWorker(fn)
        self.worker.progress.connect(on_prog)
        self.worker.log.connect(self._append_log)
        self.worker.succeeded.connect(on_done)
        self.worker.failed.connect(on_err)
        self.worker.finished.connect(self._sync_state)
        self.worker.start()
        self._sync_state()

    # ── Actions: SDK & Backup ────────────────────────────────────────────
    def _run_sdk_download(self):
        self.sdk_progress.setVisible(True)
        self.sdk_progress.setProgress(3, "Connecting to GitHub…")

        def task(on_progress, on_log, cancel_check):
            return download_and_verify_loaders(on_progress=on_progress, on_log=on_log)

        def done(_):
            self.sdk_ok = loaders_ready()
            self.sdk_progress.setVisible(False)
            self._sync_state()

        def err(msg):
            self.sdk_progress.setProgress(0, f"Error: {msg}", error=True)
            self._append_log(f"SDK setup failed: {msg}")

        self._start_worker(task, self.sdk_progress.setProgress, done, err)

    def _run_switch_storage_to_adfu(self):
        self.s2_switch_status.setVisible(True)
        self.s2_switch_status.setStyleSheet("font-size: 11.5px; color: #D4D4D8;")
        self.s2_switch_status.setText("…")

        def task(on_progress, on_log, cancel_check):
            return AdfuClient.try_switch_storage_to_adfu(on_log=on_log)

        def done(ok: bool):
            if ok:
                self.s2_switch_status.setStyleSheet("font-size: 11.5px; color: #6EE7B7;")
                self.s2_switch_status.setText("✓ " + self.t("s2_switch_ok"))
            else:
                self.s2_switch_status.setStyleSheet("font-size: 11.5px; color: #FCA5A5;")
                self.s2_switch_status.setText(self.t("s2_switch_fail"))

        def err(msg):
            self.s2_switch_status.setStyleSheet("font-size: 11.5px; color: #FCA5A5;")
            self.s2_switch_status.setText(f"Error: {msg}")

        self._start_worker(task, lambda *_: None, done, err)

    def _run_dump(self):
        self.s2_progress.setVisible(True)
        self.s2_progress.setProgress(2, "Waiting for speaker in ADFU…")
        self.btn_dump_cancel.setVisible(True)
        label = self.inp_backup_label.text().strip()

        def task(on_progress, on_log, cancel_check):
            return dump_stock_backup(
                180.0,
                on_progress=on_progress,
                on_log=on_log,
                cancel_check=cancel_check,
                label=label,
            )

        def done(info: BackupInfo):
            self.backup_info = info
            if not info.is_patched or self.recovery_info is None or self.recovery_info.is_patched:
                self.recovery_info = info
            self.btn_dump_cancel.setVisible(False)
            self._invalidate_build()
            self._load_backup_report(info.path)
            self._sync_state()

        def err(msg):
            self.btn_dump_cancel.setVisible(False)
            self.s2_progress.setProgress(0, f"Error: {msg}", error=True)
            self._append_log(f"Backup failed: {msg}")

        self._start_worker(task, self.s2_progress.setProgress, done, err)

    def _import_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, self.t("s2_btn_import"), str(app_data_dir()), "Firmware (*.bin)")
        if not path:
            return
        try:
            info = inspect_logical_image(Path(path))
            self.backup_info = info
            if not info.is_patched or self.recovery_info is None or self.recovery_info.is_patched:
                self.recovery_info = info
            self._invalidate_build()
            self._load_backup_report(info.path)
            self._append_log(f"Imported verified backup: {info.path.name} (FW v{info.fw_version})")
            self._sync_state()
        except Exception as exc:
            self._append_log(f"Invalid backup: {exc}")
            self.s2_dot.setColor("#F87171")
            self.s2_status_lbl.setText(f"Error: {exc}")

    # ── Actions: Sound Page ──────────────────────────────────────────────
    def _event_binding(self, event_key: str):
        return {
            "poweroff": ("poweroff_mode", "poweroff_audio", self.ev_pwroff),
            "bt_conn": ("bt_conn_mode", "bt_conn_audio", self.ev_bt),
            "batt_low": ("batt_low_mode", "batt_low_audio", self.ev_batt),
        }[event_key]

    def _on_select_preset(self, pid: str):
        self.sound_opts.poweron_preset = pid
        self.sound_opts.active_theme_id = None
        self.s3_audio_err.setVisible(False)
        self._sync_slot_rows()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_db_changed(self, db: int):
        self.sound_opts.poweron_db = int(db)
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_event_mode(self, event_key: str, mode: str):
        mode_attr, audio_attr, row = self._event_binding(event_key)
        prev_mode = getattr(self.sound_opts, mode_attr)
        setattr(self.sound_opts, mode_attr, mode)
        if mode == "custom" and not getattr(self.sound_opts, audio_attr):
            picked = self._pick_event_audio(event_key, from_mode_switch=True)
            if not picked:
                setattr(self.sound_opts, mode_attr, prev_mode)
                row.setMode(prev_mode)
        self.sound_opts.active_theme_id = None
        self._refresh_event_rows()
        self._sync_slot_rows()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _pick_event_audio(self, event_key: str, from_mode_switch: bool = False) -> bool:
        filt = "Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.aiff *.aif)"
        path, _ = QFileDialog.getOpenFileName(self, self.t("p_custom_name"), str(Path.home()), filt)
        if not path:
            return False
        self._on_event_custom_audio(event_key, Path(path))
        return True

    def _on_event_custom_audio(self, event_key: str, path: Path):
        mode_attr, audio_attr, row = self._event_binding(event_key)
        setattr(self.sound_opts, audio_attr, path)
        setattr(self.sound_opts, mode_attr, "custom")
        row.setMode("custom")
        self.sound_opts.active_theme_id = None
        self._refresh_event_rows()
        self._sync_slot_rows()
        self._autosave()
        self._invalidate_build()
        self._sync_state()
        self._on_preview_event(event_key)

    def _on_preview_event(self, event_key: str):
        mode_attr, audio_attr, _ = self._event_binding(event_key)
        mode = getattr(self.sound_opts, mode_attr)
        audio_p = getattr(self.sound_opts, audio_attr)
        bp = self.backup_info.path if self.backup_info else None
        try:
            wav = render_event_preview_wav(event_key, mode, audio_p, self.sound_opts.poweron_db, backup_path=bp)
            if wav:
                self.s3_audio_err.setVisible(False)
                play_wav(wav)
        except Exception as exc:
            self.s3_audio_err.setText(self.t("s3_preview_err", err=exc))
            self.s3_audio_err.setVisible(True)
            self._append_log(f"Event preview error ({event_key}): {exc}")

    def _on_preview_preset(self, pid: str):
        bp = self.backup_info.path if self.backup_info else None
        try:
            if pid in ("stock", "quieter"):
                wav = render_slot_preview_wav(39, pid, self.sound_opts.poweron_db, backup_path=bp)
            else:
                wav = render_preview_wav(pid, self.sound_opts.poweron_db, self.sound_opts.custom_audio)
            if wav:
                self.s3_audio_err.setVisible(False)
                play_wav(wav)
        except Exception as exc:
            self.s3_audio_err.setText(self.t("s3_preview_err", err=exc))
            self.s3_audio_err.setVisible(True)
            self._append_log(f"Preview error: {exc}")

    def _pick_custom_audio(self):
        filt = "Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.aiff *.aif)"
        path, _ = QFileDialog.getOpenFileName(self, self.t("p_custom_name"), str(Path.home()), filt)
        if path:
            self._on_custom_audio_selected(Path(path))

    def _on_custom_audio_selected(self, path: Path):
        self.sound_opts.custom_audio = path
        self.sound_opts.poweron_preset = "custom"
        self._refresh_drop_zone()
        self._autosave()
        self._invalidate_build()
        self._sync_state()
        self._on_preview_preset("custom")

    # ── Actions: Speaker Settings (CONFIG.BIN) ───────────────────────────
    def _is_bt_name_valid(self) -> bool:
        if not self.edit_cfg:
            return True
        txt = self.inp_bt_name.text().strip()
        if not txt:
            return False
        try:
            raw = txt.encode("ascii")
        except UnicodeEncodeError:
            return False
        return len(raw) <= self.edit_cfg.bt_name_max_len

    def _on_bt_name_changed(self, text: str):
        if not self.edit_cfg:
            return
        self.edit_cfg.bt_name = text
        self.cfg_bt_cnt.setText(f"{len(text)} / {self.edit_cfg.bt_name_max_len}")
        valid = self._is_bt_name_valid()
        self.cfg_bt_err.setVisible(not valid and bool(text.strip()))
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_cfg_slider(self, _=None):
        if not self.edit_cfg:
            return
        self.edit_cfg.idle_poweroff_min = self.sl_idle.value()
        self.edit_cfg.bt_waitpair_min = self.sl_wait.value()
        self.edit_cfg.default_volume = self.sl_defvol.value()
        self.edit_cfg.reset_volume_on_boot = self.chk_rstvol.isChecked()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_maxvol_changed(self, v: int):
        if not self.edit_cfg:
            return
        self.edit_cfg.max_volume_poweron = v
        if self.sl_minvol.value() > v:
            self.sl_minvol.setValue(v, emit=False)
            self.edit_cfg.min_volume_poweron = v
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _on_minvol_changed(self, v: int):
        if not self.edit_cfg:
            return
        self.edit_cfg.min_volume_poweron = v
        if self.sl_maxvol.value() < v:
            self.sl_maxvol.setValue(v, emit=False)
            self.edit_cfg.max_volume_poweron = v
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    def _reset_cfg_to_stock(self):
        if not self.stock_cfg:
            return
        self.edit_cfg = copy.deepcopy(self.stock_cfg)
        self._populate_settings_widgets()
        self._autosave()
        self._invalidate_build()
        self._sync_state()

    # ── Actions: Build, Dry-Run, Flash, Inspector, Recovery ──────────────
    def _run_build(self):
        if not self.backup_info:
            return
        try:
            info, summary = build_patched_image(
                self.backup_info.path,
                sound=self.sound_opts,
                speaker_cfg=self.edit_cfg,
                on_log=self._append_log,
            )
            self.patched_info = info
            self.build_summary = summary
            self.dry_run_ok = False
            self.s4_dry_status.setVisible(False)
            self.verdict_card.setVisible(False)
            self.s3_built_lbl.setStyleSheet("color: #34D399; font-size: 12.5px; font-weight: 500;")
            self.s3_built_lbl.setText("✓ " + self.t("s3_built_ok", n=len(summary)))
            self.cfg_err_lbl.setText("")
            self._sync_state()
            self._switch_page(PAGE_FLASH)
        except Exception as exc:
            self._append_log(f"Build error: {exc}")
            self.s3_built_lbl.setStyleSheet("color: #FCA5A5; font-size: 12.5px;")
            self.s3_built_lbl.setText(f"Error: {exc}")
            self.cfg_err_lbl.setText(f"Error: {exc}")

    def _run_dry_run(self):
        if not self.patched_info:
            return
        self.s4_dry_prog.setVisible(True)
        self.s4_dry_status.setVisible(False)
        self.btn_dry_cancel.setVisible(True)

        def task(on_progress, on_log, cancel_check):
            return dry_run_flash(self.patched_info.path, 180.0, on_progress=on_progress, on_log=on_log, cancel_check=cancel_check)

        def done(res: DryRunResult):
            self.dry_run_ok = True
            self.btn_dry_cancel.setVisible(False)
            self.s4_dry_status.setText("✓ " + self.t("s4_dry_ok", chip=res.chip_name, jedec=res.jedec_hex, kb=res.flash_kb))
            self.s4_dry_status.setVisible(True)
            self._sync_state()

        def err(msg):
            self.btn_dry_cancel.setVisible(False)
            self.s4_dry_prog.setProgress(0, f"Error: {msg}", error=True)
            self._append_log(f"Dry-run failed: {msg}")

        self._start_worker(task, self.s4_dry_prog.setProgress, done, err)

    def _run_flash(self):
        if not self.patched_info:
            return
        self.s4_write_prog.setVisible(True)
        self.verdict_card.setVisible(False)
        self.btn_flash_cancel.setVisible(True)

        def task(on_progress, on_log, cancel_check):
            return flash_and_verify(self.patched_info.path, 180.0, on_progress=on_progress, on_log=on_log, cancel_check=cancel_check)

        def done(res: FlashResult):
            self.btn_flash_cancel.setVisible(False)
            self.verdict_card.setVisible(True)
            if res.passed:
                self.verdict_card.setObjectName("SuccessBanner")
                self.verdict_title.setStyleSheet("font-size: 15px; font-weight: 600; color: #6EE7B7;")
                self.verdict_desc.setStyleSheet("font-size: 12.5px; color: #D1FAE5;")
                self.verdict_title.setText("✓ " + self.t("s4_pass_title"))
                self.verdict_desc.setText(self.t("s4_pass_desc", sec=res.elapsed_sec))
                self.nav_flash.setState(done=True)
            else:
                self.verdict_card.setObjectName("DangerBanner")
                self.verdict_title.setStyleSheet("font-size: 15px; font-weight: 600; color: #FCA5A5;")
                self.verdict_desc.setStyleSheet("font-size: 12.5px; color: #FEE2E2;")
                self.verdict_title.setText("✕ " + self.t("s4_fail_title"))
                self.verdict_desc.setText(self.t("s4_fail_desc"))
            self.verdict_card.style().unpolish(self.verdict_card)
            self.verdict_card.style().polish(self.verdict_card)

        def err(msg):
            self.btn_flash_cancel.setVisible(False)
            self.s4_write_prog.setProgress(0, f"Error: {msg}", error=True)
            self._append_log(f"Flash failed: {msg}")

        self._start_worker(task, self.s4_write_prog.setProgress, done, err)

    def _run_extract_tts(self):
        if not self.backup_info:
            return
        out_dir = app_data_dir() / "extracted" / self.backup_info.path.stem
        try:
            n = extract_all_tts_clips(self.backup_info.path, out_dir)
            self.ins_ext_status.setStyleSheet("color: #34D399; font-size: 12px;")
            self.ins_ext_status.setText("✓ " + self.t("ins_ext_ok", n=n, folder=str(out_dir)))
            self.ins_ext_status.setVisible(True)
            self._append_log(f"Extracted {n} audio clips to {out_dir}")
            self._open_folder(out_dir)
        except Exception as exc:
            self.ins_ext_status.setStyleSheet("color: #FCA5A5; font-size: 12px;")
            self.ins_ext_status.setText(f"Error: {exc}")
            self.ins_ext_status.setVisible(True)
            self._append_log(f"Extract failed: {exc}")

    def _pick_recovery_file(self):
        path, _ = QFileDialog.getOpenFileName(self, self.t("rec_btn_pick"), str(app_data_dir()), "Firmware (*.bin)")
        if not path:
            return
        try:
            self.recovery_info = inspect_logical_image(Path(path))
            self._sync_state()
        except Exception as exc:
            self._append_log(f"Invalid recovery image: {exc}")

    def _run_recovery(self):
        if not self.recovery_info:
            return
        self.rec_prog.setVisible(True)
        self.btn_rec_cancel.setVisible(True)

        def task(on_progress, on_log, cancel_check):
            return flash_and_verify(self.recovery_info.path, 180.0, on_progress=on_progress, on_log=on_log, cancel_check=cancel_check)

        def done(res: FlashResult):
            self.btn_rec_cancel.setVisible(False)
            self.rec_prog.setProgress(100, "PASS — Stock restored!" if res.passed else "FAIL — Check log", error=not res.passed)

        def err(msg):
            self.btn_rec_cancel.setVisible(False)
            self.rec_prog.setProgress(0, f"Error: {msg}", error=True)
            self._append_log(f"Recovery failed: {msg}")

        self._start_worker(task, self.rec_prog.setProgress, done, err)

    def closeEvent(self, event):
        stop_preview()
        super().closeEvent(event)
