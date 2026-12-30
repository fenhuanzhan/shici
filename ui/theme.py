"""Visual tokens and the global Qt stylesheet."""

from __future__ import annotations

PAPER = "#F2EBDD"
SURFACE = "#FAF5EA"
SURFACE_ALT = "#EDE4D4"
INK = "#132019"
INK_SOFT = "#26362D"
MUTED = "#525C53"
LINE = "#D8CDBA"
ACCENT = "#B65337"
ACCENT_DARK = "#93422B"
ACCENT_SOFT = "#EFE0D5"
MOSS = "#365543"
MOSS_SOFT = "#DDE5DB"
CREAM = "#F8F2E4"
DANGER = "#A54434"

FONT_SANS = "Microsoft YaHei UI"
FONT_SERIF = "STZhongsong"
FONT_EN = "Georgia"
CSS_SANS = '"Microsoft YaHei UI", "Segoe UI"'
CSS_SERIF = '"STZhongsong", "SimSun", "Microsoft YaHei UI"'
CSS_EN = '"Georgia", "Microsoft YaHei UI", "Segoe UI"'

SPACE_XS = 4
SPACE_S = 8
SPACE_M = 12
SPACE_L = 16
SPACE_XL = 24
SPACE_XXL = 32

RADIUS_S = 8
RADIUS_M = 10
RADIUS_L = 12

FONT_CAPTION = 12
FONT_SECONDARY = 13
FONT_BODY = 14
FONT_READING = 15
FONT_TITLE = 16
FONT_HEADWORD = 20
FONT_PAGE_TITLE = 24

MOTION_FAST = 120
MOTION_BASE = 160
MOTION_MAX = 200

POPUP_WIDTH_WORD = 440
POPUP_WIDTH_TEXT = 540


def stylesheet() -> str:
    return f"""
    * {{
        outline: none;
    }}
    QWidget {{
        color: {INK};
        font-family: {CSS_SANS};
        font-size: 14px;
        font-weight: 400;
    }}
    QStackedWidget, QStackedWidget > QWidget {{
        background: transparent;
    }}
    QWidget#Root {{
        background: {PAPER};
    }}
    QFrame#Shell {{
        background: {PAPER};
        border: 1px solid {LINE};
        border-radius: 0px;
    }}
    QFrame#Shell[chromeMaximized="true"] {{
        border: 0px solid transparent;
        border-radius: 0px;
        margin: 0px;
        padding: 0px;
    }}
    QFrame#Sidebar {{
        background: {INK};
        border-radius: 0px;
        border: none;
    }}
    QFrame#Sidebar[chromeMaximized="true"] {{
        border-radius: 0px;
    }}
    QLabel {{
        background: transparent;
        font-weight: 400;
    }}
    QLabel#BrandName {{
        color: {CREAM};
        font-family: {CSS_SERIF};
        font-size: 27px;
        font-weight: 400;
    }}
    QLabel#BrandSub {{
        color: #B7C3B8;
        font-family: "Segoe UI", "Microsoft YaHei UI";
        font-size: {FONT_CAPTION}px;
    }}
    QLabel#SidebarFooter {{
        color: #93A094;
        font-size: {FONT_CAPTION}px;
    }}
    QLabel#KeyCap {{
        background: #2C4338;
        color: {CREAM};
        border: 1px solid #40594C;
        border-radius: 6px;
        padding: 4px 8px;
        font-family: "Segoe UI", "Microsoft YaHei UI";
        font-size: {FONT_CAPTION}px;
        font-weight: 600;
    }}
    QFrame#TitleBar {{
        background: transparent;
        border: none;
    }}
    QLabel#TitleHint {{
        color: #817F73;
        font-size: {FONT_CAPTION}px;
    }}
    QLabel#NavSection {{
        color: #93A094;
        font-size: {FONT_CAPTION}px;
        font-weight: 700;
    }}
    QPushButton#NavButton {{
        background: transparent;
        color: #C2CDC3;
        border: none;
        border-radius: {RADIUS_M}px;
        padding: 9px 12px;
        text-align: left;
        font-size: {FONT_BODY}px;
        font-weight: 400;
    }}
    QPushButton#NavButton:hover {{
        background: #2A4035;
        color: {CREAM};
    }}
    QPushButton#NavButton:checked,
    QPushButton#NavButton:checked:hover {{
        background: transparent;
        color: {INK};
        font-weight: 700;
    }}
    QLabel#NavBadge {{
        background: {MOSS};
        color: {CREAM};
        border-radius: {RADIUS_S}px;
        padding: 1px 7px;
        font-size: {FONT_CAPTION}px;
        font-weight: 600;
    }}
    QLabel#NavBadge[active="true"] {{
        background: {INK};
        color: {CREAM};
    }}
    QFrame#SidebarHint {{
        background: #22352C;
        border: 1px solid #334A3E;
        border-radius: {RADIUS_M}px;
    }}
    QLabel#SidebarHintTitle {{
        color: {CREAM};
        font-size: {FONT_CAPTION}px;
        font-weight: 700;
    }}
    QLabel#SidebarHintText {{
        color: #A8B5AB;
        font-size: {FONT_CAPTION}px;
    }}
    QLabel#PageKicker {{
        color: {MOSS};
        font-size: {FONT_CAPTION}px;
        font-weight: 700;
    }}
    QLabel#PageTitle {{
        color: {INK};
        font-family: {CSS_SERIF};
        font-size: {FONT_PAGE_TITLE}px;
        font-weight: 400;
    }}
    QLabel#PageSubtitle {{
        color: {MUTED};
        font-size: {FONT_SECONDARY}px;
    }}
    QLabel#SectionTitle {{
        color: {INK};
        font-family: {CSS_SERIF};
        font-size: 17px;
        font-weight: 400;
    }}
    QLabel#SectionKicker {{
        color: {MUTED};
        font-size: {FONT_CAPTION}px;
        font-weight: 600;
    }}
    QLabel#StatInlineValue {{
        color: {INK};
        font-family: {CSS_EN};
        font-size: {FONT_TITLE}px;
        font-weight: 700;
    }}
    QLabel#Muted {{
        color: {MUTED};
        font-size: 13px;
    }}
    QLabel#Faint {{
        color: #5C655D;
        font-size: 12px;
    }}
    QLabel#SourceText {{
        color: {INK};
        font-family: {CSS_EN};
        font-size: 17px;
    }}
    QLabel#TranslationText {{
        color: {INK};
        font-family: {CSS_SANS};
        font-size: 16px;
    }}
    QLabel#Phonetic {{
        color: {MUTED};
        font-family: "Segoe UI", "Lucida Sans Unicode", "Microsoft YaHei UI";
        font-size: {FONT_SECONDARY}px;
    }}
    QFrame#Card {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: {RADIUS_L}px;
    }}
    QFrame#StatCard {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: {RADIUS_L}px;
    }}
    QFrame#AccentCard {{
        background: {MOSS};
        border: 1px solid {MOSS};
        border-radius: {RADIUS_L}px;
    }}
    QLabel#StatValue {{
        color: {INK};
        font-family: "{FONT_EN}";
        font-size: 32px;
        font-weight: 600;
    }}
    QLabel#StatLabel {{
        color: {MUTED};
        font-size: 12px;
    }}
    QLabel#AccentTitle {{
        color: {CREAM};
        font-family: {CSS_SERIF};
        font-size: 19px;
        font-weight: 400;
    }}
    QLabel#AccentText {{
        color: #D2DCD2;
        font-size: 13px;
    }}
    QLabel#AccentNumber {{
        color: {CREAM};
        font-family: {CSS_EN};
        font-size: 34px;
        font-weight: 700;
    }}
    QLabel#Pill {{
        background: {SURFACE_ALT};
        color: {INK_SOFT};
        border: 1px solid {LINE};
        border-radius: {RADIUS_S}px;
        padding: 2px 8px;
        font-size: {FONT_CAPTION}px;
        font-weight: 600;
    }}
    QLabel#PillAccent {{
        background: {ACCENT_SOFT};
        color: {ACCENT_DARK};
        border: none;
        border-radius: {RADIUS_S}px;
        padding: 2px 8px;
        font-size: {FONT_CAPTION}px;
        font-weight: 600;
    }}
    QPushButton {{
        font-family: {CSS_SANS};
        font-size: 13px;
        font-weight: 400;
    }}
    QPushButton[role="primary"] {{
        background: {INK};
        color: {CREAM};
        border: 1px solid {INK};
        border-radius: 10px;
        padding: 9px 16px;
        font-weight: 600;
    }}
    QPushButton[role="primary"]:hover {{
        background: {MOSS};
        border-color: {MOSS};
    }}
    QPushButton[role="primary"]:pressed {{
        background: #1A2922;
    }}
    QPushButton[role="primary"]:disabled {{
        background: #B9C0B8;
        border-color: #B9C0B8;
        color: #EFECE4;
    }}
    QPushButton[role="accent"] {{
        background: {ACCENT};
        color: {CREAM};
        border: 1px solid {ACCENT};
        border-radius: 10px;
        padding: 9px 16px;
        font-weight: 600;
    }}
    QPushButton[role="accent"]:hover {{
        background: {ACCENT_DARK};
        border-color: {ACCENT_DARK};
    }}
    QPushButton[role="accent"]:disabled {{
        background: #D7B4A8;
        border-color: #D7B4A8;
        color: #F7F1E9;
    }}
    QPushButton[role="ghost"] {{
        background: transparent;
        color: {INK_SOFT};
        border: 1px solid {LINE};
        border-radius: 10px;
        padding: 8px 14px;
    }}
    QPushButton[role="ghost"]:hover {{
        background: {SURFACE_ALT};
        border-color: #C9BFAE;
    }}
    QPushButton[role="ghost"]:disabled {{
        background: transparent;
        color: #B6B1A4;
        border-color: #E5DEC9;
    }}
    QPushButton[role="soft"] {{
        background: {SURFACE_ALT};
        color: {INK_SOFT};
        border: 1px solid transparent;
        border-radius: {RADIUS_S}px;
        padding: 7px 12px;
    }}
    QPushButton[role="soft"]:hover {{
        background: #E5DDCC;
    }}
    QPushButton[role="danger"] {{
        background: transparent;
        color: {DANGER};
        border: 1px solid #E2C6BC;
        border-radius: {RADIUS_S}px;
        padding: 7px 12px;
    }}
    QPushButton[role="danger"]:hover {{
        background: #F5E3DB;
    }}
    QPushButton[role="danger"]:disabled {{
        background: transparent;
        color: #CCA59D;
        border-color: #EBDCD6;
    }}
    QPushButton[role="dangerSolid"] {{
        background: {DANGER};
        color: {CREAM};
        border: 1px solid {DANGER};
        border-radius: 10px;
        padding: 9px 16px;
        font-weight: 600;
    }}
    QPushButton[role="dangerSolid"]:hover {{
        background: #8F382B;
        border-color: #8F382B;
    }}
    QPushButton[role="cream"] {{
        background: {CREAM};
        color: {INK};
        border: 1px solid {CREAM};
        border-radius: 10px;
        padding: 9px 16px;
        font-weight: 600;
    }}
    QPushButton[role="cream"]:hover {{
        background: #FFFFFF;
        border-color: #FFFFFF;
    }}
    QPushButton[role="cream"]:disabled {{
        background: rgba(248, 242, 228, 0.42);
        border-color: rgba(248, 242, 228, 0.3);
        color: rgba(32, 49, 41, 0.52);
    }}
    QPushButton[role="creamGhost"] {{
        background: rgba(248, 242, 228, 0.20);
        color: {CREAM};
        border: 1px solid rgba(248, 242, 228, 0.62);
        border-radius: {RADIUS_M}px;
        padding: 9px 14px;
        font-weight: 600;
    }}
    QPushButton[role="creamGhost"]:hover {{
        background: rgba(248, 242, 228, 0.30);
        border-color: {CREAM};
    }}
    QPushButton[role="creamGhost"]:disabled {{
        background: rgba(248, 242, 228, 0.06);
        border-color: rgba(248, 242, 228, 0.2);
        color: rgba(248, 242, 228, 0.48);
    }}
    QPushButton[role="link"] {{
        background: transparent;
        color: {ACCENT_DARK};
        border: none;
        padding: 4px 0;
        text-align: left;
        font-weight: 600;
    }}
    QPushButton[role="link"]:hover {{
        color: {ACCENT};
    }}
    QPushButton#WindowButton, QPushButton#CloseButton {{
        background: transparent;
        border: none;
        border-radius: 7px;
    }}
    QPushButton#WindowButton:hover {{
        background: {SURFACE_ALT};
    }}
    QPushButton#WindowButton:pressed {{
        background: {LINE};
    }}
    QPushButton#CloseButton:hover {{
        background: #EADBD2;
    }}
    QPushButton#CloseButton:pressed {{
        background: #DFC8BB;
    }}
    QPushButton#IconButton {{
        background: transparent;
        border: none;
        border-radius: 8px;
        padding: 5px;
    }}
    QPushButton#IconButton:hover {{
        background: {SURFACE_ALT};
    }}
    QPushButton#FilterChip {{
        background: transparent;
        color: {MUTED};
        border: 1px solid {LINE};
        border-radius: {RADIUS_S}px;
        padding: 5px 12px;
        font-size: {FONT_CAPTION}px;
        font-weight: 400;
    }}
    QPushButton#FilterChip:hover {{
        background: {SURFACE_ALT};
        color: {INK};
    }}
    QPushButton#FilterChip:checked {{
        background: {INK};
        color: {CREAM};
        border-color: {INK};
        font-weight: 700;
    }}
    QFrame#SegmentedBar {{
        background: {SURFACE_ALT};
        border: 1px solid {LINE};
        border-radius: {RADIUS_M}px;
    }}
    QPushButton#SegmentButton {{
        background: transparent;
        color: {MUTED};
        border: none;
        border-radius: 8px;
        padding: 5px 13px;
        font-size: 12px;
        font-weight: 400;
    }}
    QPushButton#SegmentButton:hover {{
        color: {INK};
    }}
    QPushButton#SegmentButton:checked,
    QPushButton#SegmentButton:checked:hover {{
        background: transparent;
        color: {INK};
        font-weight: 700;
    }}
    QPushButton#SegmentButtonInk {{
        background: transparent;
        color: {MUTED};
        border: none;
        border-radius: 8px;
        padding: 5px 14px;
        font-size: 12px;
        font-weight: 400;
    }}
    QPushButton#SegmentButtonInk:hover {{
        color: {INK};
    }}
    QPushButton#SegmentButtonInk:checked,
    QPushButton#SegmentButtonInk:checked:hover {{
        background: transparent;
        color: {CREAM};
        font-weight: 700;
    }}
    QLabel#SaveStatusPill {{
        background: {MOSS_SOFT};
        color: {MOSS};
        border-radius: {RADIUS_S}px;
        padding: 4px 12px;
        font-size: {FONT_CAPTION}px;
        font-weight: 600;
    }}
    QLabel#SaveStatusPill[dirty="true"] {{
        background: {SURFACE_ALT};
        color: {INK_SOFT};
    }}
    QLineEdit#SearchInput {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: {RADIUS_M}px;
        padding: 8px 12px;
        selection-background-color: {ACCENT_SOFT};
        selection-color: {INK};
    }}
    QLineEdit#SearchInput:focus {{
        border-color: #B9AC96;
    }}
    QLineEdit, QComboBox, QSpinBox {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: {RADIUS_S}px;
        padding: 7px 10px;
        min-height: 20px;
        selection-background-color: {ACCENT_SOFT};
        selection-color: {INK};
    }}
    QComboBox {{
        padding: 7px 28px 7px 10px;
    }}
    QSpinBox {{
        padding: 7px 26px 7px 10px;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border-color: #B9AC96;
    }}
    QLineEdit[capturing="true"], QLineEdit[capturing="true"]:focus {{
        border: 1.5px solid {ACCENT};
        background: {ACCENT_SOFT};
        color: {INK};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background: {SURFACE};
        border: 1px solid {LINE};
        selection-background-color: {ACCENT_SOFT};
        selection-color: {INK};
        outline: none;
        padding: 3px;
    }}
    QSpinBox::up-button, QSpinBox::down-button {{
        width: 18px;
        border: none;
        background: transparent;
    }}
    QTextEdit, QPlainTextEdit {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: 10px;
        padding: 8px;
        selection-background-color: {ACCENT_SOFT};
        selection-color: {INK};
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollArea > QWidget > QWidget,
    QScrollArea QWidget#qt_scrollarea_viewport,
    QAbstractScrollArea::corner {{
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 2px 0;
    }}
    QScrollBar::handle:vertical {{
        background: #CFC5B3;
        border-radius: 3px;
        min-height: 26px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: #B9AC96;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: none;
        height: 0;
    }}
    QScrollArea#PopupScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollArea#PopupScrollArea QScrollBar:vertical {{
        background: transparent;
        width: 5px;
        margin: 1px 0;
    }}
    QScrollArea#PopupScrollArea QScrollBar::handle:vertical {{
        background: #D4C8B4;
        border-radius: 2px;
        min-height: 20px;
    }}
    QScrollArea#PopupScrollArea QScrollBar::handle:vertical:hover {{
        background: #B9AA92;
    }}
    QFrame#EntryRow {{
        background: transparent;
        border: none;
        border-bottom: 1px solid {LINE};
        border-radius: 0px;
    }}
    QFrame#EntryRow:hover {{
        background: {SURFACE};
    }}
    QFrame#EntryRow[selected="true"] {{
        background: {SURFACE_ALT};
    }}
    QLabel#EntrySource {{
        color: {INK};
        font-family: "Segoe UI", "Microsoft YaHei UI";
        font-size: 15px;
        font-weight: 700;
    }}
    QLabel#EntryTranslation {{
        color: {INK_SOFT};
        font-size: 13px;
    }}
    QLabel#EntryMeta {{
        color: {MUTED};
        font-size: {FONT_CAPTION}px;
    }}
    QFrame#BatchBar {{
        background: {SURFACE_ALT};
        border: none;
        border-radius: {RADIUS_M}px;
    }}
    QLabel#BatchCount {{
        color: {INK_SOFT};
        font-size: {FONT_CAPTION}px;
        font-weight: 700;
    }}
    QFrame#ReviewBubbleCard {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: {RADIUS_L}px;
    }}
    QFrame#ReviewBubbleCard[hover="true"] {{
        background: {CREAM};
        border-color: {ACCENT};
    }}
    QFrame#ReviewBubbleCard[rating="know"] {{
        background: #E9F0E8;
        border: 1.5px solid {MOSS};
    }}
    QFrame#ReviewBubbleCard[rating="fuzzy"] {{
        background: #F6EFE2;
        border: 1.5px solid #C68A3E;
    }}
    QFrame#ReviewBubbleCard[rating="forgot"] {{
        background: #F8E8E3;
        border: 1.5px solid {DANGER};
    }}
    QLabel#ReviewBubbleWord {{
        color: {INK};
        font-family: "Segoe UI", "Microsoft YaHei UI";
        font-size: 17px;
        font-weight: 700;
    }}
    QLabel#ReviewBubbleHint {{
        color: {MUTED};
        font-size: {FONT_CAPTION}px;
    }}
    QFrame#Hairline {{
        background: {LINE};
        border: none;
        max-height: 1px;
        min-height: 1px;
    }}
    QFrame#PopupCard {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: {RADIUS_L}px;
    }}
    QLabel#PopupSource {{
        color: {INK};
        font-family: {CSS_EN};
        font-size: {FONT_HEADWORD}px;
        font-weight: 600;
    }}
    QLabel#PopupSource[density="phrase"] {{
        font-family: {CSS_SANS};
        font-size: {FONT_TITLE}px;
        font-weight: 600;
    }}
    QLabel#PopupSource[density="sentence"] {{
        color: {INK_SOFT};
        font-family: {CSS_SANS};
        font-size: {FONT_BODY}px;
        font-weight: 400;
    }}
    QLabel#PopupSource[secondary="true"] {{
        color: {MUTED};
        font-family: {CSS_SANS};
        font-size: {FONT_SECONDARY}px;
        font-weight: 400;
    }}
    QLabel#PopupPhonetic {{
        color: {MUTED};
        font-family: "Segoe UI", "Lucida Sans Unicode", "Microsoft YaHei UI";
        font-size: {FONT_SECONDARY}px;
        font-weight: 400;
    }}
    QFrame#PopupResultBox {{
        background: transparent;
        border: none;
        border-radius: 0px;
    }}
    QFrame#PopupResultBox[loading="true"] {{
        background: transparent;
        border: none;
    }}
    QLabel#PopupTranslation {{
        color: {INK};
        font-family: {CSS_SANS};
        font-size: {FONT_TITLE}px;
        font-weight: 400;
    }}
    QLabel#PopupTranslation[density="sentence"] {{
        color: {INK};
        font-family: {CSS_SANS};
        font-size: {FONT_READING}px;
        font-weight: 400;
    }}
    QLabel#PopupTranslation[loading="true"] {{
        color: {MUTED};
    }}
    QLabel#PopupContext {{
        color: {MUTED};
        font-size: {FONT_CAPTION}px;
    }}
    QFrame#ContextBox {{
        background: {SURFACE_ALT};
        border: none;
        border-radius: {RADIUS_S}px;
    }}
    QLabel#PopupStatus {{
        color: {MUTED};
        font-size: {FONT_CAPTION}px;
    }}
    QLabel#PopupStatusError {{
        color: {DANGER};
        font-size: {FONT_CAPTION}px;
    }}
    QLabel#PopupKicker {{
        color: {MUTED};
        font-size: {FONT_CAPTION}px;
    }}
    QPushButton#PopupChip {{
        background: transparent;
        color: {MUTED};
        border: none;
        border-radius: {RADIUS_S}px;
        padding: 2px 8px;
        font-size: {FONT_CAPTION}px;
        font-weight: 400;
    }}
    QPushButton#PopupChip:hover {{
        background: {SURFACE_ALT};
        color: {INK};
    }}
    QFrame#ReviewCard {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: {RADIUS_L}px;
    }}
    QLabel#ReviewWord {{
        color: {INK};
        font-family: {CSS_EN};
        font-size: 30px;
        font-weight: 700;
    }}
    QLabel#ReviewWord[density="phrase"] {{
        font-family: "Segoe UI", "Microsoft YaHei UI";
        font-size: 21px;
        font-weight: 700;
    }}
    QLabel#ReviewWord[density="sentence"] {{
        font-family: "Segoe UI", "Microsoft YaHei UI";
        font-size: 16px;
        font-weight: 700;
    }}
    QLabel#ReviewTranslation {{
        color: {INK};
        font-family: {CSS_SANS};
        font-size: 16px;
        font-weight: 400;
    }}
    QLabel#ReviewHint {{
        color: {MUTED};
        font-size: 12px;
    }}
    QProgressBar#PageReviewProgress {{
        background: #E2D9C8;
        border: none;
        border-radius: 3px;
        max-height: 6px;
        min-height: 6px;
    }}
    QProgressBar#PageReviewProgress::chunk {{
        background: {MOSS};
        border-radius: 3px;
    }}
    QProgressBar#ReviewProgress {{
        background: #E2D9C8;
        border: none;
        border-radius: 2px;
        max-height: 4px;
        min-height: 4px;
    }}
    QProgressBar#ReviewProgress::chunk {{
        background: {MOSS};
        border-radius: 2px;
    }}
    QPushButton#IconButton:checked {{
        background: {ACCENT_SOFT};
    }}
    QPushButton#IconButton:checked:hover {{
        background: #E6D2C4;
    }}
    QCheckBox {{
        color: {INK_SOFT};
        spacing: 8px;
        font-size: 13px;
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 5px;
        border: 1px solid #BFB4A1;
        background: {SURFACE};
    }}
    QCheckBox::indicator:checked {{
        background: {INK};
        border-color: {INK};
        image: none;
    }}
    QMenu {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: 10px;
        padding: 6px;
        color: {INK};
    }}
    QMenu::item {{
        padding: 7px 22px 7px 12px;
        border-radius: 6px;
        font-size: 13px;
    }}
    QMenu::item:selected {{
        background: {SURFACE_ALT};
    }}
    QMenu::item:disabled {{
        color: #A69D8F;
        background: transparent;
    }}
    QMenu::indicator {{
        width: 0px;
        height: 0px;
        margin: 0px;
        padding: 0px;
    }}
    QMenu::separator {{
        height: 1px;
        background: {LINE};
        margin: 5px 8px;
    }}
    QToolTip {{
        background: {INK};
        color: {CREAM};
        border: none;
        border-radius: 6px;
        padding: 5px 8px;
        font-size: {FONT_CAPTION}px;
    }}
    QFrame#DialogCard {{
        background: {SURFACE};
        border: 1px solid {LINE};
        border-radius: {RADIUS_L}px;
    }}
    QLabel#DialogTitle {{
        color: {INK};
        font-family: {CSS_SERIF};
        font-size: 19px;
        font-weight: 400;
    }}
    QLabel#DialogText {{
        color: {INK_SOFT};
        font-size: {FONT_SECONDARY}px;
    }}
    QFrame#DialogIcon {{
        background: {MOSS_SOFT};
        border: none;
        border-radius: {RADIUS_M}px;
    }}
    QFrame#DialogIconDanger {{
        background: #F2DED6;
        border: none;
        border-radius: {RADIUS_M}px;
    }}
    QMessageBox {{
        background: {PAPER};
    }}
    QMessageBox QLabel {{
        color: {INK};
        font-size: 12px;
    }}
    """
