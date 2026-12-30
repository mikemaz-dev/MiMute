"""PurpleFlow × Raycast obsidian monochrome design system."""

QSS = """
QMainWindow, QWidget#RootWindow {
    background-color: #09090B;
    color: #FAFAFA;
    font-family: -apple-system, "SF Pro Text", "SF Pro Display", "Segoe UI", "Inter", sans-serif;
}

QFrame#Sidebar {
    background-color: #0D0D10;
    border-right: 1px solid #1B1B21;
}

QFrame#ActionFooter {
    background-color: #0D0D10;
    border-top: 1px solid #1B1B21;
}

QFrame#SurfaceCard {
    background-color: #101014;
    border: 1px solid #1E1E25;
    border-radius: 14px;
}

QFrame#SubtleBanner {
    background-color: #121217;
    border: 1px solid #22222B;
    border-radius: 12px;
}

QFrame#SuccessBanner {
    background-color: rgba(52, 211, 153, 0.08);
    border: 1px solid rgba(52, 211, 153, 0.28);
    border-radius: 12px;
}

QFrame#DangerBanner {
    background-color: rgba(248, 113, 113, 0.09);
    border: 1px solid rgba(248, 113, 113, 0.30);
    border-radius: 12px;
}

QFrame#WarnBanner {
    background-color: rgba(251, 191, 36, 0.07);
    border: 1px solid rgba(251, 191, 36, 0.26);
    border-radius: 12px;
}

QFrame#ListShell {
    background-color: #101014;
    border: 1px solid #1E1E25;
    border-radius: 14px;
}

QLabel#HeroTitle {
    color: #FAFAFA;
    font-size: 28px;
    font-weight: 500;
    letter-spacing: -0.6px;
}

QLabel#PageTitle {
    color: #FAFAFA;
    font-size: 22px;
    font-weight: 500;
    letter-spacing: -0.4px;
}

QLabel#PageSubtitle {
    color: #71717A;
    font-size: 13px;
}

QLabel#SectionLabel {
    color: #52525B;
    font-size: 11.5px;
    font-weight: 600;
    letter-spacing: 0.4px;
}

QLabel#CardTitle {
    color: #F4F4F5;
    font-size: 14px;
    font-weight: 600;
}

QLabel#CardBody {
    color: #71717A;
    font-size: 12.5px;
}

QLabel#MonoPill {
    background-color: #141419;
    border: 1px solid #23232C;
    border-radius: 8px;
    padding: 6px 10px;
    color: #A1A1AA;
    font-family: "Menlo", "Monaco", "Consolas", monospace;
    font-size: 11.5px;
}

QLabel#Keycap {
    background-color: #1A1A21;
    border: 1px solid #2A2A34;
    border-radius: 5px;
    padding: 2px 6px;
    color: #A1A1AA;
    font-family: "Menlo", "Monaco", "Consolas", monospace;
    font-size: 10.5px;
}

/* Primary button: crisp Raycast / Vercel off-white pill */
QPushButton#PrimaryBtn {
    background-color: #F4F4F5;
    color: #09090B;
    border: 1px solid #F4F4F5;
    border-radius: 9px;
    padding: 8px 18px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #FFFFFF;
    border-color: #FFFFFF;
}
QPushButton#PrimaryBtn:pressed {
    background-color: #D4D4D8;
    border-color: #D4D4D8;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #18181F;
    border: 1px solid #24242E;
    color: #52525B;
}

/* Secondary button: refined obsidian zinc */
QPushButton#SecondaryBtn {
    background-color: #16161C;
    color: #E4E4E7;
    border: 1px solid #262630;
    border-radius: 9px;
    padding: 8px 15px;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#SecondaryBtn:hover {
    background-color: #1E1E26;
    border-color: #343442;
    color: #FFFFFF;
}
QPushButton#SecondaryBtn:pressed {
    background-color: #121217;
}
QPushButton#SecondaryBtn:disabled {
    color: #52525B;
    border-color: #1C1C22;
}

QPushButton#DangerBtn {
    background-color: rgba(248, 113, 113, 0.14);
    color: #FCA5A5;
    border: 1px solid rgba(248, 113, 113, 0.34);
    border-radius: 9px;
    padding: 9px 18px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#DangerBtn:hover {
    background-color: rgba(248, 113, 113, 0.24);
    color: #FFFFFF;
}
QPushButton#DangerBtn:disabled {
    background-color: #18181E;
    color: #52525B;
    border-color: #22222B;
}

QPushButton#GhostBtn {
    background-color: transparent;
    color: #71717A;
    border: none;
    border-radius: 7px;
    padding: 5px 9px;
    font-size: 12px;
    font-weight: 500;
    text-align: left;
}
QPushButton#GhostBtn:hover {
    background-color: #17171D;
    color: #E4E4E7;
}

QProgressBar#ModernProgress {
    background-color: #1B1B22;
    border: none;
    border-radius: 3px;
    max-height: 5px;
    min-height: 5px;
}
QProgressBar#ModernProgress::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #A855F7, stop:1 #6366F1);
    border-radius: 3px;
}

QPlainTextEdit#LogView {
    background-color: #08080A;
    color: #A1A1AA;
    border: 1px solid #1C1C22;
    border-radius: 10px;
    padding: 10px;
    font-family: "Menlo", "Monaco", "Consolas", monospace;
    font-size: 11px;
}

QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.12);
    border-radius: 3px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(255, 255, 255, 0.22);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    height: 0px;
}

/* Text inputs (Raycast obsidian field) */
QLineEdit#ModernInput {
    background-color: #14141A;
    color: #FAFAFA;
    border: 1px solid #262632;
    border-radius: 9px;
    padding: 9px 12px;
    font-size: 13.5px;
    selection-background-color: #A855F7;
    selection-color: #FFFFFF;
}
QLineEdit#ModernInput:focus {
    border: 1px solid #A855F7;
    background-color: #17171F;
}
QLineEdit#ModernInput:disabled {
    color: #52525B;
    border-color: #1C1C22;
}

/* Monochrome obsidian ComboBox (profile / theme / slot selector) */
QComboBox#ModernCombo {
    combobox-popup: 0;
    background-color: #14141A;
    color: #F4F4F5;
    border: 1px solid #262632;
    border-radius: 8px;
    padding: 5px 28px 5px 11px;
    font-size: 12.5px;
    min-height: 20px;
}
QComboBox#ModernCombo:hover {
    border-color: #38384A;
    background-color: #181820;
}
QComboBox#ModernCombo:focus,
QComboBox#ModernCombo:on {
    border-color: #A855F7;
}
QComboBox#ModernCombo::drop-down {
    border: none;
    width: 24px;
    background: transparent;
}
QComboBox#ModernCombo::down-arrow {
    image: none;
    width: 0px;
    height: 0px;
}
QListView#ObsidianPopupView {
    background-color: #13131A;
    color: #E4E4E7;
    border: 1px solid #2E2E3E;
    border-radius: 10px;
    padding: 5px;
    outline: 0;
    selection-background-color: transparent;
    selection-color: #FFFFFF;
}
QListView#ObsidianPopupView::item {
    min-height: 26px;
    padding: 4px 10px;
    border-radius: 6px;
    border: none;
    color: #D4D4D8;
    background-color: transparent;
}
QListView#ObsidianPopupView::item:hover {
    background-color: #1E1E2B;
    color: #FAFAFA;
}
QListView#ObsidianPopupView::item:selected {
    background-color: rgba(168, 85, 247, 0.24);
    color: #FFFFFF;
}

/* Monochrome PurpleFlow/Raycast Slider */
QSlider#ModernSlider::groove:horizontal {
    height: 4px;
    background: #1D1D25;
    border-radius: 2px;
}
QSlider#ModernSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #A855F7, stop:1 #818CF8);
    border-radius: 2px;
}
QSlider#ModernSlider::handle:horizontal {
    background: #FAFAFA;
    border: 1px solid #272731;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}
QSlider#ModernSlider::handle:horizontal:hover {
    background: #FFFFFF;
    border: 1px solid #A855F7;
}
QSlider#ModernSlider::handle:horizontal:disabled {
    background: #3F3F46;
}

/* Segmented preset chips */
QPushButton#ChipBtn {
    background-color: #15151C;
    color: #A1A1AA;
    border: 1px solid #23232D;
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 11.5px;
    font-weight: 500;
}
QPushButton#ChipBtn:hover {
    background-color: #1D1D26;
    color: #F4F4F5;
    border-color: #323240;
}
QPushButton#ChipBtn[active="true"] {
    background-color: #242430;
    color: #FAFAFA;
    border: 1px solid #4C3F6E;
}

/* DSP EQ Preset buttons with clear selected highlight */
QPushButton#EqPresetBtn {
    background-color: #15151C;
    color: #A1A1AA;
    border: 1px solid #262632;
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 11.5px;
    font-weight: 500;
}
QPushButton#EqPresetBtn:hover {
    background-color: #1C1C26;
    border-color: #3A3A4E;
    color: #FAFAFA;
}
QPushButton#EqPresetBtn[active="true"] {
    background-color: rgba(168, 85, 247, 0.20);
    color: #FFFFFF;
    border: 1px solid #A855F7;
    font-weight: 600;
}

/* Inspector file table */
QTableWidget#InspectorTable {
    background-color: transparent;
    alternate-background-color: #121217;
    border: none;
    gridline-color: #191920;
    color: #D4D4D8;
    font-size: 12px;
    selection-background-color: #1C1C26;
    selection-color: #FAFAFA;
}
QTableWidget#InspectorTable::item {
    padding: 5px 10px;
    border-bottom: 1px solid #17171E;
}
QHeaderView::section {
    background-color: #131319;
    color: #71717A;
    border: none;
    border-bottom: 1px solid #1E1E26;
    padding: 6px 10px;
    font-size: 11px;
    font-weight: 600;
    text-align: left;
}

QToolTip {
    background-color: #14141B;
    color: #E4E4E7;
    border: 1px solid #2C2C38;
    border-radius: 7px;
    padding: 5px 9px;
    font-size: 11.5px;
}
"""
