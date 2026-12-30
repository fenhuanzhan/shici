"""Frameless main window: editorial sidebar, four pages, tray-friendly close."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import (
    QAbstractAnimation,
    QEvent,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QCloseEvent, QColor, QGuiApplication, QIcon, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.database import Database
from core.hotkey import format_hotkey
from core.paths import APP_NAME, VERSION
from ui import theme
from ui.animation import Motion, dur, reduced_motion, set_reduced_motion, stop_anim
from ui.dashboard import DashboardPage
from ui.icons import icon, logo_pixmap
from ui.library import LibraryPage
from ui.particles import AmbientParticles
from ui.review import ReviewPage
from ui.settings import SettingsPage
from ui.widgets import FadeStackedWidget, icon_button

HTCLIENT, HTCAPTION = 1, 2
HTLEFT, HTRIGHT, HTTOP, HTBOTTOM = 10, 11, 12, 15
HTTOPLEFT, HTTOPRIGHT, HTBOTTOMLEFT, HTBOTTOMRIGHT = 13, 14, 16, 17
WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084

GWL_STYLE = -16
WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOOWNERZORDER = 0x0200
SWP_FRAMECHANGED = 0x0020
MONITOR_DEFAULTTONEAREST = 2
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2


class _NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class _MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


class NavIndicator(QWidget):
    """Sliding cream pill behind the active sidebar navigation button."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.CREAM))
        painter.drawRoundedRect(QRectF(self.rect()), float(theme.RADIUS_M), float(theme.RADIUS_M))
        painter.end()


class NavButton(QPushButton):
    def __init__(self, label: str, icon_name: str, parent: QWidget | None = None):
        super().__init__(label, parent)
        self.setObjectName("NavButton")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        self._icon_name = icon_name
        self._badge = QLabel(self)
        self._badge.setObjectName("NavBadge")
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._badge.hide()
        self.toggled.connect(self._update_icon)
        self._update_icon(False)

    def _update_icon(self, checked: bool) -> None:
        color = theme.INK if checked else "#B9C4BA"
        self.setIcon(icon(self._icon_name, color, 18))
        self._badge.setProperty("active", "true" if checked else "false")
        self._badge.style().unpolish(self._badge)
        self._badge.style().polish(self._badge)

    def set_badge(self, count: int) -> None:
        value = max(0, int(count))
        if value <= 0:
            self._badge.hide()
            return
        self._badge.setText("99+" if value > 99 else str(value))
        self._badge.adjustSize()
        self._place_badge()
        self._badge.show()

    def _place_badge(self) -> None:
        bw = max(22, self._badge.sizeHint().width())
        bh = max(18, self._badge.sizeHint().height())
        x = max(0, self.width() - bw - theme.SPACE_S)
        y = max(0, (self.height() - bh) // 2)
        self._badge.setGeometry(x, y, bw, bh)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self._badge.isHidden():
            self._place_badge()


class TitleBar(QFrame):
    maximize_toggle_requested = Signal()

    def __init__(self, hint: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TitleBar")
        self.setFixedHeight(38)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 0, 12, 0)
        layout.setSpacing(8)

        self.hint = QLabel("")
        self.hint.setObjectName("TitleHint")
        self.hint.setVisible(False)
        layout.addWidget(self.hint)
        layout.addStretch(1)

        self.min_button = icon_button("minimize", "最小化", color=theme.MUTED, size=16)
        self.max_button = icon_button("maximize", "最大化", color=theme.MUTED, size=16)
        self.close_button = icon_button("close", "关闭到托盘", color=theme.MUTED, size=16)
        for button in (self.min_button, self.max_button, self.close_button):
            button.setObjectName("WindowButton")
            button.setFixedSize(34, 30)
            layout.addWidget(button)
        self.close_button.setObjectName("CloseButton")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if sys.platform != "win32" and event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if sys.platform != "win32" and event.button() == Qt.MouseButton.LeftButton:
            self.maximize_toggle_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class Sidebar(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(238)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 26, 18, 20)
        layout.setSpacing(5)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(38))
        logo.setFixedSize(38, 38)
        brand.addWidget(logo)
        wordmark = QVBoxLayout()
        wordmark.setSpacing(0)
        name = QLabel(APP_NAME)
        name.setObjectName("BrandName")
        sub = QLabel("READING COMPANION")
        sub.setObjectName("BrandSub")
        wordmark.addWidget(name)
        wordmark.addWidget(sub)
        brand.addLayout(wordmark, 1)
        layout.addLayout(brand)
        layout.addSpacing(28)

        section = QLabel("收 集")
        section.setObjectName("NavSection")
        layout.addWidget(section)
        layout.addSpacing(4)
        self.today_button = NavButton("今天", "home")
        self.library_button = NavButton("生词本", "book")
        self.review_button = NavButton("温故", "cards")
        for button in (self.today_button, self.library_button, self.review_button):
            button.setMinimumHeight(40)
            layout.addWidget(button)

        layout.addSpacing(16)
        section2 = QLabel("空 间")
        section2.setObjectName("NavSection")
        layout.addWidget(section2)
        layout.addSpacing(4)
        self.settings_button = NavButton("设置", "settings")
        self.settings_button.setMinimumHeight(40)
        layout.addWidget(self.settings_button)
        layout.addStretch(1)

        hint = QFrame()
        hint.setObjectName("SidebarHint")
        hint_layout = QVBoxLayout(hint)
        hint_layout.setContentsMargins(12, 10, 12, 10)
        hint_layout.setSpacing(6)
        self.hint_title = QLabel("快捷键")
        self.hint_title.setObjectName("SidebarHintTitle")
        hint_layout.addWidget(self.hint_title)
        self.hint_text = QLabel("划词即查 · 随时呼出")
        self.hint_text.setObjectName("SidebarHintText")
        self.hint_text.setWordWrap(True)
        hint_layout.addWidget(self.hint_text)
        self.shortcut_caps = QLabel("翻译  Alt + Q\n润色  Alt + E\nOCR  Alt + O")
        self.shortcut_caps.setObjectName("KeyCap")
        self.shortcut_caps.setWordWrap(True)
        self.shortcut_caps.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.shortcut_caps.setMinimumHeight(20)
        hint_layout.addWidget(self.shortcut_caps)
        layout.addWidget(hint)
        layout.addSpacing(10)

        footer = QLabel(f"v{VERSION} · 本地词库")
        footer.setObjectName("SidebarFooter")
        layout.addWidget(footer)

        self.indicator = NavIndicator(self)
        self.indicator.lower()
        self._indicator_anim: QPropertyAnimation | None = None
        for button in (
            self.today_button,
            self.library_button,
            self.review_button,
            self.settings_button,
        ):
            button.toggled.connect(
                lambda checked, b=button: self.move_indicator(b) if checked else None
            )

    def move_indicator(self, button: QPushButton, animate: bool = True) -> None:
        target = button.geometry()
        if target.isEmpty():
            return
        stop_anim(self, "_indicator_anim")
        d = dur(Motion.BASE) if animate else 0
        if d == 0 or not self.isVisible() or self.indicator.geometry().isEmpty():
            self.indicator.setGeometry(target)
            self.indicator.show()
            return
        anim = QPropertyAnimation(self.indicator, b"geometry", self)
        anim.setDuration(d)
        anim.setStartValue(self.indicator.geometry())
        anim.setEndValue(target)
        anim.setEasingCurve(Motion.EMPHASIZED)
        anim.finished.connect(self._on_indicator_finished)
        self._indicator_anim = anim
        anim.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)

    def _on_indicator_finished(self) -> None:
        anim = self._indicator_anim
        self._indicator_anim = None
        if anim is not None:
            try:
                anim.deleteLater()
            except RuntimeError:
                pass

    def _snap_indicator(self) -> None:
        for button in (
            self.today_button,
            self.library_button,
            self.review_button,
            self.settings_button,
        ):
            if button.isChecked():
                self.move_indicator(button, animate=False)
                break

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._snap_indicator)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self._snap_indicator)

    def set_shortcuts(self, translate: str, ocr: str, polish: str = "Alt+E") -> None:
        def _lbl(seq: str) -> str:
            text = format_hotkey(seq, spaced=True)
            return text if text else "已停用"

        t_text = _lbl(translate)
        p_text = _lbl(polish)
        o_text = _lbl(ocr)
        self.shortcut_caps.setText(f"翻译  {t_text}\n润色  {p_text}\nOCR  {o_text}")
        self.shortcut_caps.setToolTip(
            f"翻译：{format_hotkey(translate) or '已停用'}    "
            f"润色：{format_hotkey(polish) or '已停用'}    "
            f"截图 OCR：{format_hotkey(ocr) or '已停用'}"
        )


class MainWindow(QMainWindow):
    translate_requested = Signal()
    polish_requested = Signal()
    ocr_requested = Signal()
    review_requested = Signal()
    rain_review_requested = Signal()
    stop_rain_requested = Signal()
    ui_review_started = Signal()
    speak_requested = Signal(str, str)
    settings_saved = Signal(dict)
    hotkey_capture_started = Signal()
    hotkey_capture_finished = Signal()
    data_changed = Signal()
    hidden_to_tray = Signal()
    quit_requested = Signal()

    PAGE_ORDER = ("today", "library", "review", "settings")
    PAGE_TITLES = {
        "today": "今天 · 收集与重逢",
        "library": "生词本 · 所有遇见",
        "review": "温故 · 让记忆再停留",
        "settings": "设置 · 按你的节奏",
    }

    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(logo_pixmap(64)))
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(1200, 800)
        self.setMinimumSize(980, 660)
        self._quitting = False
        self._win32_chrome_applied = False
        self._dirty_pages: set[str] = set()

        root = QWidget()
        root.setObjectName("Root")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        self.setCentralWidget(root)

        self.shell = QFrame()
        self.shell.setObjectName("Shell")
        root_layout.addWidget(self.shell)
        shell_layout = QHBoxLayout(self.shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        self.sidebar = Sidebar()
        shell_layout.addWidget(self.sidebar)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        self.title_bar = TitleBar(self.PAGE_TITLES["today"])
        self.title_bar.min_button.clicked.connect(self.showMinimized)
        self.title_bar.max_button.clicked.connect(self._toggle_maximize)
        self.title_bar.close_button.clicked.connect(self.close)
        self.title_bar.maximize_toggle_requested.connect(self._toggle_maximize)
        right_layout.addWidget(self.title_bar)

        self.stack = FadeStackedWidget()
        self.dashboard = DashboardPage(db)
        self.library = LibraryPage(db)
        self.review = ReviewPage(db)
        self.settings = SettingsPage(db)
        for page in (self.dashboard, self.library, self.review, self.settings):
            self.stack.addWidget(page)
        set_reduced_motion(db.get_bool("reduce_motion", False))
        self.particles = AmbientParticles(self.stack, count=12)
        self.particles.setGeometry(self.stack.rect())
        self.particles.set_enabled(not reduced_motion())
        self.particles.raise_()
        right_layout.addWidget(self.stack, 1)
        shell_layout.addWidget(right, 1)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self.nav_buttons = {
            "today": self.sidebar.today_button,
            "library": self.sidebar.library_button,
            "review": self.sidebar.review_button,
            "settings": self.sidebar.settings_button,
        }
        for key, button in self.nav_buttons.items():
            self._nav_group.addButton(button)
            button.clicked.connect(lambda checked=False, k=key: self.show_page(k))
        self.sidebar.today_button.setChecked(True)
        self.stack.setCurrentIndex(0)
        self.sidebar.set_shortcuts(
            db.get_setting("hotkey", "Alt+Q"),
            db.get_setting("ocr_hotkey", "Alt+O"),
            db.get_setting("polish_hotkey", "Alt+E"),
        )

        # page wiring
        self.dashboard.translate_requested.connect(self.translate_requested)
        self.dashboard.polish_requested.connect(self.polish_requested)
        self.dashboard.ocr_requested.connect(self.ocr_requested)
        self.dashboard.library_requested.connect(lambda: self.show_page("library"))
        self.dashboard.review_requested.connect(self.open_ui_review)
        self.dashboard.rain_review_requested.connect(self.rain_review_requested)
        self.dashboard.entry_requested.connect(self._open_entry)
        self.review.ui_review_started.connect(self.ui_review_started)
        self.review.rain_requested.connect(self.rain_review_requested)
        self.review.rain_stop_requested.connect(self.stop_rain_requested)
        self.library.translate_requested.connect(self.translate_requested)
        self.library.changed.connect(self._on_data_changed)
        self.library.speak_requested.connect(self._speak)
        self.review.translate_requested.connect(self.translate_requested)
        self.review.changed.connect(self._on_data_changed)
        self.review.speak_requested.connect(self._speak)
        self.settings.saved.connect(lambda values: self.settings_saved.emit(values))
        self.settings.saved.connect(self._on_settings_saved)
        self.settings.hotkey_capture_started.connect(self.hotkey_capture_started)
        self.settings.hotkey_capture_finished.connect(self.hotkey_capture_finished)
        self.settings.data_cleared.connect(self._on_data_changed)
        self.settings.data_cleared.connect(self.refresh_all)

        self.refresh_all()

    # ------------------------------------------------------------------ navigation
    def show_page(self, key: str) -> None:
        if key not in self.PAGE_ORDER:
            return
        index = self.PAGE_ORDER.index(key)
        old = self.stack.currentIndex()
        if key == "review" and self.review.stack.currentIndex() == 2:
            self.review.reset_to_idle()
        elif key == "today":
            self.dashboard.refresh()
        elif key == "library":
            self.library.refresh()
        elif key == "review":
            self.review.refresh()
        elif key == "settings":
            self.settings.load()
        self._dirty_pages.discard(key)
        self.stack.fade_to(index, direction=(1 if index > old else -1))
        self.particles.raise_()
        self.nav_buttons[key].setChecked(True)
        self.title_bar.hint.setText(self.PAGE_TITLES[key])

    def open_ui_review(self) -> None:
        self.show_page("review")
        self.review.start()

    def _open_review_page(self) -> None:
        self.show_page("review")

    def _open_entry(self, entry_id: int) -> None:
        self.show_page("library")
        self.library._select_entry(entry_id)

    def _on_data_changed(self) -> None:
        self.refresh_all()
        self.data_changed.emit()

    def _speak(self, text: str, language: str) -> None:
        self.speak_requested.emit(text, language)

    def _on_settings_saved(self, values: dict) -> None:
        set_reduced_motion(
            bool(values.get("reduce_motion", self.db.get_bool("reduce_motion", False)))
        )
        self.particles.set_enabled(not reduced_motion())
        self.sidebar.set_shortcuts(
            values.get("hotkey", self.db.get_setting("hotkey", "Alt+Q")),
            values.get("ocr_hotkey", self.db.get_setting("ocr_hotkey", "Alt+O")),
            values.get("polish_hotkey", self.db.get_setting("polish_hotkey", "Alt+E")),
        )
        self.refresh_all()

    def refresh_all(self) -> None:
        if getattr(self, "_quitting", False) or getattr(self.db, "_closed", False):
            return
        stats = self.db.stats()
        due = int(stats.get("due", 0))
        self.sidebar.review_button.setText("温故")
        self.sidebar.review_button.set_badge(due)
        if not self.isVisible() or self.isMinimized():
            self._dirty_pages.update(("today", "library", "review"))
            return
        current_key = self.PAGE_ORDER[self.stack.currentIndex()]
        self._dirty_pages.update({"today", "library", "review"} - {current_key})
        self._dirty_pages.discard(current_key)
        if current_key == "today":
            self.dashboard.refresh()
        elif current_key == "library":
            self.library.refresh()
        elif current_key == "review":
            self.review.refresh()

    def _flush_dirty_current_page(self) -> None:
        current_key = self.PAGE_ORDER[self.stack.currentIndex()]
        if current_key not in self._dirty_pages:
            return
        self._dirty_pages.discard(current_key)
        if current_key == "today":
            self.dashboard.refresh()
        elif current_key == "library":
            self.library.refresh()
        elif current_key == "review":
            self.review.refresh()

    # ------------------------------------------------------------------ window
    def _toggle_maximize(self) -> None:
        if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
            hwnd = int(self.winId())
            if hwnd:
                user32 = ctypes.windll.user32
                cmd = 9 if user32.IsZoomed(wintypes.HWND(hwnd)) else 3  # SW_RESTORE : SW_MAXIMIZE
                user32.ShowWindow(wintypes.HWND(hwnd), cmd)
                self._sync_max_icon()
                self._sync_max_style()
                QTimer.singleShot(0, self._sync_max_style)
                return
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_max_icon()
        self._sync_max_style()
        QTimer.singleShot(0, self._sync_max_style)

    def _sync_max_icon(self) -> None:
        name = "restore" if self.isMaximized() else "maximize"
        self.title_bar.max_button.setIcon(icon(name, theme.MUTED, 16))

    def _sync_max_style(self) -> None:
        maximized = self.isMaximized() or self.isFullScreen()
        value = "true" if maximized else "false"
        self.shell.setContentsMargins(0, 0, 0, 0)
        changed = False
        for widget in (self.shell, self.sidebar):
            if str(widget.property("chromeMaximized") or "") != value:
                widget.setProperty("chromeMaximized", value)
                widget.style().unpolish(widget)
                widget.style().polish(widget)
                widget.update()
                changed = True
        if changed:
            if self.shell.layout() is not None:
                self.shell.layout().invalidate()
                self.shell.layout().activate()
            self.shell.updateGeometry()

    def _install_win32_chrome(self) -> None:
        if self._win32_chrome_applied or sys.platform != "win32" or QGuiApplication.platformName() != "windows":
            return
        try:
            hwnd = int(self.winId())
            if not hwnd:
                return
            user32 = ctypes.windll.user32
            get_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
            set_style = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
            style = int(get_style(wintypes.HWND(hwnd), GWL_STYLE))
            new_style = (
                (style & ~WS_POPUP)
                | WS_CAPTION
                | WS_THICKFRAME
                | WS_MINIMIZEBOX
                | WS_MAXIMIZEBOX
                | WS_SYSMENU
            )
            if new_style != style:
                set_style(wintypes.HWND(hwnd), GWL_STYLE, ctypes.c_ssize_t(new_style))
                user32.SetWindowPos(
                    wintypes.HWND(hwnd),
                    0,
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOOWNERZORDER | SWP_FRAMECHANGED,
                )
            dwmapi = ctypes.windll.dwmapi
            margins = _MARGINS(0, 0, 0, 1)
            dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(margins))
            corner_pref = ctypes.c_int(DWMWCP_ROUND)
            dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                DWMWA_WINDOW_CORNER_PREFERENCE,
                ctypes.byref(corner_pref),
                ctypes.sizeof(corner_pref),
            )
            self._win32_chrome_applied = True
        except Exception:
            pass

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "particles"):
            self.particles.setGeometry(self.stack.rect())

    def changeEvent(self, event) -> None:  # noqa: N802
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_max_icon()
            self._sync_max_style()
            QTimer.singleShot(0, self._sync_max_style)
        super().changeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        self._install_win32_chrome()
        super().showEvent(event)
        self._sync_max_icon()
        self._sync_max_style()
        self.particles.setGeometry(self.stack.rect())
        self._flush_dirty_current_page()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._quitting:
            event.accept()
            return
        event.ignore()
        self.hide()
        self.hidden_to_tray.emit()

    def quit(self) -> None:
        self._quitting = True
        self.close()

    def nativeEvent(self, event_type, message):  # noqa: N802
        if sys.platform == "win32" and event_type == "windows_generic_MSG":
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_NCCALCSIZE and msg.wParam:
                    user32 = ctypes.windll.user32
                    if user32.IsZoomed(msg.hWnd):
                        params = ctypes.cast(msg.lParam, ctypes.POINTER(_NCCALCSIZE_PARAMS)).contents
                        mon = user32.MonitorFromWindow(msg.hWnd, MONITOR_DEFAULTTONEAREST)
                        if mon:
                            mi = _MONITORINFO()
                            mi.cbSize = ctypes.sizeof(_MONITORINFO)
                            if user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
                                params.rgrc[0] = mi.rcWork
                                if (
                                    mi.rcWork.left == mi.rcMonitor.left
                                    and mi.rcWork.top == mi.rcMonitor.top
                                    and mi.rcWork.right == mi.rcMonitor.right
                                    and mi.rcWork.bottom == mi.rcMonitor.bottom
                                ):
                                    params.rgrc[0].bottom -= 1
                    return True, 0

                if msg.message == WM_NCHITTEST:
                    user32 = ctypes.windll.user32
                    x = ctypes.c_short(msg.lParam & 0xFFFF).value
                    y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
                    win_rect = wintypes.RECT()
                    if user32.GetWindowRect(msg.hWnd, ctypes.byref(win_rect)):
                        dpr = self.devicePixelRatioF() or 1.0
                        if not user32.IsZoomed(msg.hWnd):
                            border = max(5, int(round(6 * dpr)))
                            left = (x - win_rect.left) <= border
                            right = (win_rect.right - x) <= border
                            top = (y - win_rect.top) <= border
                            bottom = (win_rect.bottom - y) <= border
                            if top and left:
                                return True, HTTOPLEFT
                            if top and right:
                                return True, HTTOPRIGHT
                            if bottom and left:
                                return True, HTBOTTOMLEFT
                            if bottom and right:
                                return True, HTBOTTOMRIGHT
                            if left:
                                return True, HTLEFT
                            if right:
                                return True, HTRIGHT
                            if top:
                                return True, HTTOP
                            if bottom:
                                return True, HTBOTTOM

                        lx = int((x - win_rect.left) / dpr)
                        ly = int((y - win_rect.top) / dpr)
                        child = self.childAt(QPoint(lx, ly))
                        if child is not None and (
                            child is self.title_bar or self.title_bar.isAncestorOf(child)
                        ):
                            caption_buttons = (
                                self.title_bar.min_button,
                                self.title_bar.max_button,
                                self.title_bar.close_button,
                            )
                            if child in caption_buttons or any(
                                btn.isAncestorOf(child) for btn in caption_buttons
                            ):
                                return True, HTCLIENT
                            return True, HTCAPTION
            except Exception:
                pass
        return super().nativeEvent(event_type, message)
