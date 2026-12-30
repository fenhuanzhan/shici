"""Floating pieces: the desktop orb, the translation card and the review card."""

from __future__ import annotations

import ctypes
import difflib
import html
import math
import random
import re
import time
from typing import Any

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QObject,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSequentialAnimationGroup,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QPainter, QPen, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.database import human_time
from core.selection import CapturedSelection, is_own_window
from core.translator import POLISH_STYLES, PolishResult, TranslationResult
from ui import theme
from ui.animation import (
    animate_window_geometry,
    fade_in_widget,
    fade_in_window,
    fade_out_window,
    reduced_motion,
    stop_anim,
)
from ui.icons import icon, logo_pixmap
from ui.particles import ParticleBurst, burst, dissolve_widget
from ui.popup_format import (
    ERROR_TITLES,
    classify_error,
    has_pos,
    parse_word_senses,
    render_senses_html,
)
from ui.widgets import ElidedLabel, Pill, apply_text_density, icon_button, make_button

_FLAGS = (
    Qt.WindowType.Tool
    | Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
)

TRANSLATION_ENGINES: tuple[tuple[str, str, str], ...] = (
    ("mymemory", "本地词典优先", "词典优先"),
    ("local", "本地大模型", "本地模型"),
    ("openai", "云端大模型", "云端模型"),
    ("deepl", "DeepL", "DeepL"),
)


def _paint_card_shadow(painter: QPainter, card: QWidget, radius: float, layers: int = 4) -> None:
    """Draw a cheap, anti-aliased drop shadow behind a rounded card without QGraphicsDropShadowEffect."""
    if not card.isVisible():
        return
    base = QRectF(card.geometry())
    if base.isEmpty():
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    for i in range(layers, 0, -1):
        alpha = max(2, int(16 * ((layers - i + 1) / layers) ** 1.6))
        spread = i * 1.2
        offset_y = i * 0.65
        painter.setBrush(QColor(24, 38, 30, alpha))
        painter.drawRoundedRect(
            base.adjusted(-spread, -spread + offset_y, spread, spread + offset_y),
            radius + spread * 0.35,
            radius + spread * 0.35,
        )
    painter.restore()


def _clip(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


_DIFF_TOKEN_RE = re.compile(r"[A-Za-z0-9_']+|[\u4e00-\u9fff]|\s+|[^\w\s]")


def render_polish_diff_html(source: str, polished: str) -> str:
    """Render an inline HTML diff between *source* and *polished* without mutating copy/replace text."""
    src_tokens = _DIFF_TOKEN_RE.findall(source or "")
    new_tokens = _DIFF_TOKEN_RE.findall(polished or "")
    matcher = difflib.SequenceMatcher(None, src_tokens, new_tokens, autojunk=False)
    chunks: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            chunks.append(html.escape("".join(new_tokens[j1:j2])))
        elif tag == "delete":
            removed = html.escape("".join(src_tokens[i1:i2]))
            if removed.strip():
                chunks.append(
                    f'<span style="color:#9A8B79; text-decoration:line-through; background-color:#F4EBE0;">{removed}</span>'
                )
        elif tag == "insert":
            added = html.escape("".join(new_tokens[j1:j2]))
            if added.strip():
                chunks.append(
                    f'<span style="color:#164829; background-color:#E5F0E5; font-weight:700;">{added}</span>'
                )
            else:
                chunks.append(added)
        elif tag == "replace":
            removed = html.escape("".join(src_tokens[i1:i2]))
            added = html.escape("".join(new_tokens[j1:j2]))
            sep = " " if (removed.strip() and added.strip()) else ""
            if removed.strip():
                chunks.append(
                    f'<span style="color:#9A8B79; text-decoration:line-through; background-color:#F4EBE0;">{removed}</span>'
                )
            if added:
                chunks.append(
                    f'{sep}<span style="color:#164829; background-color:#E5F0E5; font-weight:700;">{added}</span>'
                )
    return "".join(chunks).replace("\n", "<br/>")


def _wrapped_label_height(label: QLabel, width: int) -> int:
    label.setMinimumHeight(0)
    text = label.text() or ""
    if not text:
        return 0
    label.ensurePolished()
    margins = label.contentsMargins()
    avail = max(80, int(width) - margins.left() - margins.right())
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setDefaultFont(label.font())
    doc.setTextWidth(avail)
    if label.textFormat() == Qt.TextFormat.RichText:
        doc.setHtml(text)
    else:
        doc.setPlainText(text)
    fm = QFontMetrics(label.font())
    plain_ref = re.sub(r"<[^>]+>", "", text) if label.textFormat() == Qt.TextFormat.RichText else text
    rect = fm.boundingRect(
        QRect(0, 0, avail, 24000),
        Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
        html.unescape(plain_ref),
    )
    content_h = int(math.ceil(max(doc.size().height(), rect.height(), fm.height())))
    return content_h + margins.top() + margins.bottom() + 6


def _make_popup_scroll(content: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setObjectName("PopupScrollArea")
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    scroll.setWidget(content)
    return scroll


class _StylePulseBar(QWidget):
    """Lightweight 2px hairline divider that doubles as a progress indicator when busy."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(2)
        self._mode = "idle"  # "idle" | "busy" | "flash"
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(18)
        self._timer.timeout.connect(self._tick)

    def start_busy(self) -> None:
        self._mode = "busy"
        self._phase = 0.0
        if reduced_motion():
            self._timer.stop()
            self.update()
            return
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def flash_done(self) -> None:
        if reduced_motion():
            self.stop()
            return
        self._mode = "flash"
        self._phase = 0.0
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def stop(self) -> None:
        self._timer.stop()
        if self._mode != "idle":
            self._mode = "idle"
            self.update()

    def _tick(self) -> None:
        if self._mode == "busy":
            self._phase = (self._phase + 0.045) % 1.35
        elif self._mode == "flash":
            self._phase += 0.11
            if self._phase >= 1.15:
                self.stop()
                return
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        w = max(1, self.width())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._mode == "idle":
            painter.setBrush(QColor(theme.LINE))
            painter.drawRect(QRectF(0, 0.5, w, 1.0))
            painter.end()
            return
        painter.setBrush(QColor(theme.LINE))
        painter.drawRoundedRect(QRectF(0, 0, w, 2), 1.0, 1.0)
        if self._mode == "busy":
            if reduced_motion():
                bar_w = max(36.0, w * 0.4)
                painter.setBrush(QColor(theme.ACCENT))
                painter.drawRoundedRect(QRectF(0, 0, bar_w, 2), 1.0, 1.0)
            else:
                bar_w = max(44.0, w * 0.28)
                x = -bar_w + self._phase * (w + bar_w) / 1.35
                painter.setBrush(QColor(theme.MOSS))
                painter.drawRoundedRect(QRectF(x, 0, bar_w, 2), 1.0, 1.0)
        else:
            alpha = max(0, int(230 * (1.0 - max(0.0, self._phase - 0.35) / 0.8)))
            bar_w = min(float(w), max(24.0, w * min(1.0, self._phase * 1.15)))
            color = QColor(theme.MOSS)
            color.setAlpha(alpha)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(0, 0, bar_w, 2), 1.0, 1.0)
        painter.end()


class TranslationPopup(QWidget):
    save_requested = Signal()
    retry_requested = Signal()
    polish_requested = Signal(str)
    replace_requested = Signal()
    translate_current_requested = Signal()
    engine_toggle_requested = Signal()
    engine_selected = Signal(str)
    polish_source_selected = Signal(str)
    speak_requested = Signal(str, str)
    dismissed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(_FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("拾词 · 翻译")
        self._mode = "translate"  # "translate" | "polish"
        self._engine_mode = "mymemory"
        self._polish_source = "auto"
        self._polish_effective = "local"
        self._polish_style = "fluent"
        self._polish_results: dict[str, PolishResult] = {}
        self._polish_source_key: tuple[str, str] | tuple[()] = ()
        self._show_polish_diff = True
        self._translation_first = False
        self._captured: CapturedSelection | None = None
        self._result: TranslationResult | None = None
        self._polish_result: PolishResult | None = None
        self._pinned = False
        self._saved = False
        self._passive = False
        self._modal_guard = False
        self._closing = False
        self._anchor_pos: QPoint | None = None
        self._status_error = False
        self._burst_token = 0
        self._drag_origin: QPoint | None = None
        self._shown_at = 0.0
        self._initial_fg_hwnd = 0
        self._prev_lbtn = False
        self._prev_rbtn = False
        self._outside_timer = QTimer(self)
        self._outside_timer.setInterval(45)
        self._outside_timer.timeout.connect(self._poll_outside_dismiss)
        self._pulse_delay = QTimer(self)
        self._pulse_delay.setSingleShot(True)
        self._pulse_delay.setInterval(150)
        self._pulse_delay.timeout.connect(self._on_pulse_delay)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(theme.SPACE_M, theme.SPACE_S, theme.SPACE_M, theme.SPACE_M + 2)
        self._card = QFrame()
        self._card.setObjectName("PopupCard")
        outer.addWidget(self._card)
        layout = QVBoxLayout(self._card)
        layout.setContentsMargins(theme.SPACE_L, theme.SPACE_M, theme.SPACE_L, theme.SPACE_M)
        layout.setSpacing(theme.SPACE_S)
        self._card_layout = layout

        header = QHBoxLayout()
        header.setSpacing(theme.SPACE_XS)
        self.from_label = ElidedLabel("译文")
        self.from_label.setObjectName("PopupKicker")
        header.addWidget(self.from_label, 1)
        self.provider_chip = QPushButton("词典优先 ▾")
        self.provider_chip.setObjectName("PopupChip")
        self.provider_chip.setToolTip("点击直接切换翻译源")
        self.provider_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.provider_chip.clicked.connect(self._open_provider_menu)
        self.provider_chip.setVisible(False)
        header.addWidget(self.provider_chip)
        self.pin_button = icon_button("pin", "钉住，不随点击外部关闭", size=16)
        self.pin_button.setCheckable(True)
        self.pin_button.toggled.connect(self._set_pinned)
        self.close_button = icon_button("close", "关闭", size=16)
        self.close_button.clicked.connect(lambda: self.dismiss(animated=True))
        for button in (self.pin_button, self.close_button):
            header.addWidget(button)
        layout.addLayout(header)

        self.source_block = QWidget()
        source_block_layout = QVBoxLayout(self.source_block)
        source_block_layout.setContentsMargins(0, 0, 0, 0)
        source_block_layout.setSpacing(theme.SPACE_XS)
        title_row = QHBoxLayout()
        title_row.setSpacing(theme.SPACE_S)
        self.source_label = QLabel()
        self.source_label.setObjectName("PopupSource")
        self.source_label.setWordWrap(True)
        self.source_label.setContentsMargins(0, 1, 2, 2)
        self.source_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.source_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.source_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source_scroll = _make_popup_scroll(self.source_label)
        self.source_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        title_row.addWidget(self.source_scroll, 1)
        self.kind_pill = Pill("单词")
        self.kind_pill.setVisible(False)
        title_row.addWidget(self.kind_pill, 0, Qt.AlignmentFlag.AlignTop)
        source_block_layout.addLayout(title_row)
        self.phonetic_label = QLabel()
        self.phonetic_label.setObjectName("PopupPhonetic")
        self.phonetic_label.setVisible(False)
        source_block_layout.addWidget(self.phonetic_label)
        layout.addWidget(self.source_block)

        self.style_bar = QWidget()
        style_layout = QHBoxLayout(self.style_bar)
        style_layout.setContentsMargins(0, 0, 0, 0)
        style_layout.setSpacing(6)
        self._style_group = QButtonGroup(self)
        self._style_group.setExclusive(True)
        self._style_buttons: dict[str, QPushButton] = {}
        for style_key, (style_label, *_) in POLISH_STYLES.items():
            chip = QPushButton(style_label)
            chip.setObjectName("FilterChip")
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda checked=False, k=style_key: self._select_polish_style(k))
            self._style_group.addButton(chip)
            self._style_buttons[style_key] = chip
            style_layout.addWidget(chip)
        style_layout.addStretch(1)
        self.diff_toggle_chip = QPushButton("对比")
        self.diff_toggle_chip.setObjectName("FilterChip")
        self.diff_toggle_chip.setCheckable(True)
        self.diff_toggle_chip.setChecked(True)
        self.diff_toggle_chip.setToolTip("高亮显示润色前后用词与增删对比")
        self.diff_toggle_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.diff_toggle_chip.toggled.connect(self._on_diff_toggled)
        self.diff_toggle_chip.setVisible(False)
        style_layout.addWidget(self.diff_toggle_chip)
        self.style_bar.setVisible(False)
        layout.addWidget(self.style_bar)

        self.engine_bar = QWidget()
        engine_layout = QHBoxLayout(self.engine_bar)
        engine_layout.setContentsMargins(0, 0, 0, 0)
        engine_layout.setSpacing(6)
        self._engine_group = QButtonGroup(self)
        self._engine_group.setExclusive(True)
        self._engine_buttons: dict[str, QPushButton] = {}
        for eng_key, eng_label, _short in TRANSLATION_ENGINES:
            chip = QPushButton(eng_label)
            chip.setObjectName("FilterChip")
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _c=False, k=eng_key: self._select_engine(k))
            self._engine_group.addButton(chip)
            self._engine_buttons[eng_key] = chip
            engine_layout.addWidget(chip)
        engine_layout.addStretch(1)
        self.engine_bar.setVisible(False)
        layout.addWidget(self.engine_bar)

        self.style_pulse = _StylePulseBar(self)
        self.style_pulse.setVisible(True)
        layout.addWidget(self.style_pulse)

        self.body_widget = QWidget()
        body_layout = QVBoxLayout(self.body_widget)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(theme.SPACE_S)

        self.result_box = QFrame()
        self.result_box.setObjectName("PopupResultBox")
        result_layout = QVBoxLayout(self.result_box)
        result_layout.setContentsMargins(0, 0, 0, 0)
        result_layout.setSpacing(0)
        self.translation_label = QLabel()
        self.translation_label.setObjectName("PopupTranslation")
        self.translation_label.setWordWrap(True)
        self.translation_label.setContentsMargins(0, 1, 2, 4)
        self.translation_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.translation_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.translation_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result_scroll = _make_popup_scroll(self.translation_label)
        self.result_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        result_layout.addWidget(self.result_scroll)
        body_layout.addWidget(self.result_box)

        self.context_box = QFrame()
        self.context_box.setObjectName("ContextBox")
        context_layout = QHBoxLayout(self.context_box)
        context_layout.setContentsMargins(10, 7, 10, 7)
        context_layout.setSpacing(theme.SPACE_S)
        self.context_label = QLabel()
        self.context_label.setObjectName("PopupContext")
        self.context_label.setWordWrap(True)
        context_layout.addWidget(self.context_label)
        body_layout.addWidget(self.context_box)
        layout.addWidget(self.body_widget)

        footer = QHBoxLayout()
        footer.setSpacing(theme.SPACE_XS + 2)
        self.status_label = QLabel("")
        self.status_label.setObjectName("PopupStatus")
        self.status_label.setWordWrap(False)
        footer.addWidget(self.status_label, 1)
        self.retry_button = make_button("重试", "ghost")
        self.retry_button.setVisible(False)
        self.retry_button.clicked.connect(lambda: self.retry_requested.emit())
        footer.addWidget(self.retry_button)
        self.engine_switch_button = make_button("本地模型", "ghost", icon_name="refresh")
        self.engine_switch_button.setVisible(False)
        self.engine_switch_button.clicked.connect(lambda: self.engine_toggle_requested.emit())
        footer.addWidget(self.engine_switch_button)
        self.mode_switch_button = make_button("润色", "ghost", icon_name="wand")
        self.mode_switch_button.setVisible(False)
        self.mode_switch_button.clicked.connect(self._switch_mode)
        footer.addWidget(self.mode_switch_button)
        self.replace_button = make_button("替换原文", "soft", icon_name="edit")
        self.replace_button.setVisible(False)
        self.replace_button.clicked.connect(lambda: self.replace_requested.emit())
        footer.addWidget(self.replace_button)
        self.speak_button = icon_button("speaker", "朗读原文", size=16)
        self.speak_button.clicked.connect(self._speak)
        self.copy_button = icon_button("copy", "复制结果", size=16)
        self.copy_button.clicked.connect(self._copy)
        footer.addWidget(self.speak_button)
        footer.addWidget(self.copy_button)
        self.save_button = make_button("收藏", "primary", icon_name="plus")
        self.save_button.setToolTip("收藏到生词本（Ctrl+Enter）")
        self.save_button.clicked.connect(self._primary_action)
        footer.addWidget(self.save_button)
        layout.addLayout(footer)
        self._apply_width("word")

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        _paint_card_shadow(painter, self._card, float(theme.RADIUS_L))
        painter.end()

    def _on_pulse_delay(self) -> None:
        if self._mode == "translate" and self._result is None and self.isVisible() and not self._closing:
            self.style_pulse.start_busy()

    def _apply_width(self, density: str) -> None:
        target = theme.POPUP_WIDTH_TEXT if density in {"sentence", "polish"} else theme.POPUP_WIDTH_WORD
        anchor = self.pos() if self.isVisible() else QCursor.pos()
        screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        if screen:
            max_w = max(320, screen.availableGeometry().width() - 16)
            target = min(target, max_w)
        if self.width() != target:
            self.setFixedWidth(target)

    def _apply_reading_order(self, translation_first: bool) -> None:
        target = bool(translation_first)
        if self._translation_first == target:
            return
        self._translation_first = target
        widgets = (
            self.source_block,
            self.style_bar,
            self.engine_bar,
            self.style_pulse,
            self.body_widget,
        )
        for w in widgets:
            self._card_layout.removeWidget(w)
        ordered = (
            (self.body_widget, self.style_pulse, self.source_block, self.style_bar, self.engine_bar)
            if target
            else (self.source_block, self.style_bar, self.engine_bar, self.style_pulse, self.body_widget)
        )
        for idx, w in enumerate(ordered, start=1):
            self._card_layout.insertWidget(idx, w)
        self.source_label.setProperty("secondary", "true" if target else "false")
        self._repolish(self.source_label)

    # ------------------------------------------------------------------ content
    def set_modal_guard(self, active: bool) -> None:
        self._modal_guard = bool(active)
        if active:
            self._outside_timer.stop()
        elif self.isVisible() and not self._pinned and not self._passive and not self._closing:
            self._start_outside_watch()

    def _set_result_loading(self, loading: bool) -> None:
        val = "true" if loading else "false"
        for w in (self.result_box, self.translation_label):
            if str(w.property("loading") or "") != val:
                w.setProperty("loading", val)
                self._repolish(w)

    def _sync_style_chips(self, active_style: str) -> None:
        self._polish_style = active_style if active_style in POLISH_STYLES else "fluent"
        for key, chip in self._style_buttons.items():
            chip.blockSignals(True)
            chip.setChecked(key == self._polish_style)
            chip.blockSignals(False)

    def _sync_engine_controls(self, engine_mode: str = "mymemory") -> None:
        valid = {k for k, *_ in TRANSLATION_ENGINES}
        resolved = engine_mode if engine_mode in valid else "mymemory"
        self._engine_mode = resolved
        for key, chip in self._engine_buttons.items():
            chip.blockSignals(True)
            chip.setChecked(key == resolved)
            chip.blockSignals(False)
        short_label = next((s for k, _, s in TRANSLATION_ENGINES if k == resolved), "词典优先")
        self.provider_chip.setText(f"{short_label} ▾")
        if resolved == "local":
            self.engine_switch_button.setText("用词典")
            self.engine_switch_button.setToolTip("切换回本地词典优先翻译")
        else:
            self.engine_switch_button.setText("本地模型")
            self.engine_switch_button.setToolTip("切换到本地大模型重新翻译当前内容")

    def _select_engine(self, engine_key: str) -> None:
        valid = {k for k, *_ in TRANSLATION_ENGINES}
        target = engine_key if engine_key in valid else "mymemory"
        self._sync_engine_controls(target)
        self.engine_selected.emit(target)

    def _sync_polish_controls(self, source: str = "auto", effective: str = "local") -> None:
        self._polish_source = source if source in {"auto", "local", "cloud"} else "auto"
        self._polish_effective = effective if effective in {"local", "cloud"} else "local"
        target_label = "云端模型" if self._polish_effective == "cloud" else "本地模型"
        self.provider_chip.setText(f"润色：{target_label} ▾")
        if self._polish_source == "auto":
            tip = f"润色来源：自动（当前跟随翻译源，使用{target_label}）。点击可切换"
        else:
            tip = f"润色来源：{target_label}（已固定）。点击可切换"
        self.provider_chip.setToolTip(tip)

    def clear_polish_session_cache(self) -> None:
        self._polish_results.clear()
        self._polish_source_key: tuple[str, str] | tuple[()] = ()

    def _open_provider_menu(self) -> None:
        menu = QMenu(self)
        actions: dict[Any, str] = {}
        if self._mode == "polish":
            current_target = "云端模型" if self._polish_effective == "cloud" else "本地模型"
            items = (
                ("auto", f"自动（跟随翻译源，当前：{current_target}）"),
                ("cloud", "云端大模型"),
                ("local", "本地大模型"),
            )
            active = self._polish_source
            for key, label in items:
                act = menu.addAction(
                    icon("check", theme.ACCENT, 15) if key == active else QIcon(),
                    label,
                )
                actions[act] = key
        else:
            for key, label, _short in TRANSLATION_ENGINES:
                act = menu.addAction(
                    icon("check", theme.ACCENT, 15) if key == self._engine_mode else QIcon(),
                    label,
                )
                actions[act] = key
        self.set_modal_guard(True)
        try:
            chosen = menu.exec(self.provider_chip.mapToGlobal(QPoint(0, self.provider_chip.height() + 4)))
        finally:
            self.set_modal_guard(False)
        if chosen not in actions:
            return
        if self._mode == "polish":
            target = actions[chosen]
            self._sync_polish_controls(
                target,
                self._polish_effective if target == "auto" else target,
            )
            self.polish_source_selected.emit(target)
        else:
            self._select_engine(actions[chosen])

    def _reset_session_polish_if_needed(self, text: str, effective: str | None = None) -> None:
        route = effective if effective in {"local", "cloud"} else self._polish_effective
        key = ((text or "").strip(), route)
        if key != self._polish_source_key:
            self._polish_results.clear()
            self._polish_source_key = key

    def get_cached_polish(self, style: str, effective: str | None = None) -> PolishResult | None:
        if not self._captured:
            return None
        route = effective if effective in {"local", "cloud"} else self._polish_effective
        key = ((self._captured.text or "").strip(), route)
        if key != self._polish_source_key:
            return None
        return self._polish_results.get(style)

    def _sync_text_bounds(self, *, keep_result_min: bool = False) -> None:
        self.setMinimumHeight(0)
        popup_w = max(320, self.width() or theme.POPUP_WIDTH_WORD)
        outer_m = self.layout().contentsMargins() if self.layout() else None
        card_m = self._card_layout.contentsMargins()
        outer_lr = (outer_m.left() + outer_m.right()) if outer_m else 0
        card_lr = card_m.left() + card_m.right()
        card_inner_w = max(180, popup_w - outer_lr - 2 - card_lr)
        pill_w = (self.kind_pill.sizeHint().width() + theme.SPACE_S) if not self.kind_pill.isHidden() else 0
        source_avail_w = max(140, card_inner_w - pill_w - (theme.SPACE_S if pill_w else 0))
        src_h = max(24, _wrapped_label_height(self.source_label, source_avail_w))
        if self._translation_first:
            self.source_label.ensurePolished()
            sm = self.source_label.contentsMargins()
            probe = QTextDocument()
            probe.setDocumentMargin(0)
            probe.setDefaultFont(self.source_label.font())
            probe.setPlainText("Ag\nBg\nCg")
            src_cap = int(math.ceil(probe.size().height())) + sm.top()
        else:
            src_cap = 188
        if src_h <= src_cap:
            self.source_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.source_scroll.setFixedHeight(src_h)
            self.source_label.setMinimumHeight(0)
            self.source_scroll.verticalScrollBar().setValue(0)
        else:
            self.source_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.source_scroll.setFixedHeight(src_cap)
            self.source_label.setMinimumHeight(src_h)

        screen = (
            QGuiApplication.screenAt(self.pos() if self.isVisible() else QCursor.pos())
            or QGuiApplication.primaryScreen()
        )
        screen_h = screen.availableGeometry().height() if screen else 900
        max_res_h = max(240, min(360, screen_h - 320))
        res_layout = self.result_box.layout()
        res_m = res_layout.contentsMargins() if res_layout else None
        res_lr = (res_m.left() + res_m.right()) if res_m else 0
        res_avail_w = max(160, card_inner_w - res_lr - 10)
        res_h = max(26, _wrapped_label_height(self.translation_label, res_avail_w))
        res_box_h = min(res_h, max_res_h)
        if keep_result_min and self.result_scroll.height() > res_box_h:
            res_box_h = self.result_scroll.height()
        if res_h <= res_box_h:
            self.result_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.result_scroll.setFixedHeight(res_box_h)
            self.translation_label.setMinimumHeight(0)
            self.result_scroll.verticalScrollBar().setValue(0)
        else:
            self.result_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.result_scroll.setFixedHeight(res_box_h)
            self.translation_label.setMinimumHeight(res_h)
        if not keep_result_min:
            self.result_box.setMinimumHeight(0)

        if not self.context_box.isHidden():
            ctx_h = max(18, _wrapped_label_height(self.context_label, card_inner_w - 24))
            self.context_label.setMinimumHeight(ctx_h)
        else:
            self.context_label.setMinimumHeight(0)
        self._card.updateGeometry()
        self.updateGeometry()

    def present_loading(self, captured: CapturedSelection) -> None:
        self._burst_token += 1
        already_visible = self.isVisible() and not self._closing
        self._closing = False
        relocate = bool(
            already_visible
            and (self._result is not None or self._polish_result is not None)
            and not self._pinned
            and captured.method != "ocr"
        )
        self._mode = "translate"
        self._captured = captured
        self._result = None
        self._polish_result = None
        self._reset_session_polish_if_needed(captured.text)
        self._saved = False
        self._outside_timer.stop()
        if not already_visible:
            self._set_passive(True)
        self.result_box.setMinimumHeight(0)
        self._set_result_loading(True)
        self._pulse_delay.stop()
        self.style_pulse.stop()
        self.style_pulse.setVisible(True)
        source = captured.text or ""
        self.from_label.set_full_text(
            f"{captured.app_name or '屏幕取词'} · {captured.window_title}"
            if captured.window_title
            else (captured.app_name or "屏幕取词")
        )
        self.source_label.setText(_clip(source, 1200))
        self.source_label.setToolTip(source if len(source) > 1200 else "")
        density = apply_text_density(self.source_label, source, captured.kind)
        self._apply_width(density)
        self._apply_reading_order(density == "sentence")
        self.style_bar.setVisible(False)
        self.engine_bar.setVisible(False)
        self.provider_chip.setVisible(False)
        self.diff_toggle_chip.setVisible(False)
        self.phonetic_label.setText("")
        self.phonetic_label.setVisible(False)
        self.kind_pill.setVisible(False)
        self.translation_label.setTextFormat(Qt.TextFormat.PlainText)
        self.translation_label.setText("正在翻译…")
        self.translation_label.setToolTip("")
        apply_text_density(self.translation_label, "", captured.kind)
        self._set_status_style(error=False)
        self.status_label.setText("")
        self.status_label.setToolTip("")
        self.retry_button.setVisible(False)
        self.engine_switch_button.setVisible(False)
        self.mode_switch_button.setVisible(False)
        self.replace_button.setVisible(False)
        self.copy_button.setVisible(True)
        self.save_button.setVisible(True)
        self.save_button.setEnabled(False)
        self.save_button.setIcon(icon("plus", theme.CREAM, 16))
        self.save_button.setText("收藏")
        self._set_context(captured.context, captured.text)
        self._sync_text_bounds()
        self._show_or_morph(relocate=relocate)
        self._pulse_delay.start()

    def present_result(
        self, captured: CapturedSelection, result: TranslationResult, *, engine_mode: str = "mymemory"
    ) -> None:
        self._burst_token += 1
        self._closing = False
        self._mode = "translate"
        self._captured = captured
        self._result = result
        self._polish_result = None
        self._reset_session_polish_if_needed(result.source or captured.text)
        self._saved = False
        self._set_passive(False)
        self.result_box.setMinimumHeight(0)
        self._set_result_loading(False)
        self._pulse_delay.stop()
        self.style_pulse.stop()
        self.style_pulse.setVisible(True)
        source = result.source or captured.text or ""
        self.from_label.set_full_text(
            f"{captured.app_name or '屏幕取词'} · {captured.window_title}"
            if captured.window_title
            else (captured.app_name or "屏幕取词")
        )
        self.source_label.setText(_clip(source, 1200))
        self.source_label.setToolTip(source if len(source) > 1200 else "")
        kind = result.kind or captured.kind
        density = apply_text_density(self.source_label, source, kind)
        self._apply_width(density)
        self._apply_reading_order(density == "sentence")
        self.style_bar.setVisible(False)
        self.engine_bar.setVisible(False)
        self.diff_toggle_chip.setVisible(False)
        phonetic = (result.phonetic or "").strip("/ ")
        self.phonetic_label.setText(f"/{phonetic}/" if phonetic else "")
        self.phonetic_label.setVisible(bool(phonetic))
        self.kind_pill.setVisible(False)
        raw_tr = (result.translation or "").strip()[:3000]
        senses_html: str | None = None
        if kind in {"word", "phrase"}:
            senses = parse_word_senses(raw_tr)
            if has_pos(senses):
                senses_html = render_senses_html(senses, theme.MUTED, theme.INK)
        if senses_html:
            self.translation_label.setTextFormat(Qt.TextFormat.RichText)
            self.translation_label.setText(senses_html)
        else:
            self.translation_label.setTextFormat(Qt.TextFormat.PlainText)
            self.translation_label.setText(_clip(result.translation, 3000))
        self.translation_label.setToolTip(result.translation if len(result.translation) > 3000 else "")
        apply_text_density(self.translation_label, result.translation, kind)
        provider = {
            "mymemory": "MyMemory",
            "youdao": "有道词典",
            "openai": "AI 翻译",
            "deepl": "DeepL",
            "google": "Google",
        }.get(result.provider, result.provider)
        is_offline_dict = "离线词典" in provider
        note_text = result.note or ""
        if is_offline_dict and note_text.startswith("本地词典"):
            note_text = note_text.replace("本地词典 · ", "").strip()
        self._set_status_style(error=False)
        status_text = f"{provider} · 离线" if is_offline_dict else provider
        tip_parts = [status_text]
        if note_text:
            tip_parts.append(note_text)
        tip_parts.append("Ctrl+Enter 收藏")
        self.status_label.setText(status_text)
        self.status_label.setToolTip(" · ".join(tip_parts))
        self.retry_button.setVisible(False)
        self._sync_engine_controls(engine_mode)
        self.provider_chip.setVisible(True)
        self.engine_switch_button.setVisible(False)
        self.mode_switch_button.setIcon(icon("wand", theme.INK_SOFT, 16))
        self.mode_switch_button.setText("润色")
        self.mode_switch_button.setToolTip("对原文进行表达润色")
        self.mode_switch_button.setVisible(True)
        self.replace_button.setVisible(False)
        self.copy_button.setVisible(True)
        self.save_button.setVisible(True)
        self.save_button.setEnabled(True)
        self.save_button.setIcon(icon("plus", theme.CREAM, 16))
        self.save_button.setText("收藏")
        self._set_context(captured.context, captured.text)
        self._sync_text_bounds()
        self._show_or_morph()

    def present_polish_loading(
        self,
        captured: CapturedSelection,
        style: str = "fluent",
        *,
        keep_position: bool = False,
        polish_source: str = "auto",
        polish_effective: str = "local",
    ) -> None:
        self._burst_token += 1
        already_visible = self.isVisible() and not self._closing
        self._closing = False
        in_place_switch = bool(already_visible and keep_position)
        relocate = bool(
            not keep_position
            and already_visible
            and (self._result is not None or self._polish_result is not None)
            and not self._pinned
            and captured.method != "ocr"
        )
        prev_result_h = self.result_box.height() if in_place_switch else 0
        had_text = bool(in_place_switch and (self._polish_result is not None or self._result is not None))

        self._mode = "polish"
        self._captured = captured
        self._polish_result = None
        self._pulse_delay.stop()
        self._apply_reading_order(False)
        self._apply_width("sentence")
        self._sync_polish_controls(polish_source, polish_effective)
        self._reset_session_polish_if_needed(captured.text, polish_effective)
        self._saved = False
        self._outside_timer.stop()
        # Only use WA_ShowWithoutActivating before initial show(); toggling it
        # on an already visible Tool HWND disrupts focus & click handling.
        if not already_visible:
            self._set_passive(True)
        self._sync_style_chips(style)
        source = captured.text or ""
        self.from_label.set_full_text(f"表达润色 · {captured.app_name or '划词'}")
        self.source_label.setText(_clip(source, 1200))
        self.source_label.setToolTip(source if len(source) > 1200 else "")
        apply_text_density(self.source_label, source, captured.kind)
        self.style_bar.setVisible(True)
        self.engine_bar.setVisible(False)
        self.provider_chip.setVisible(True)
        self.style_pulse.setVisible(True)
        self.style_pulse.start_busy()
        self.phonetic_label.setText("")
        self.phonetic_label.setVisible(False)
        label = POLISH_STYLES.get(self._polish_style, ("自然流畅", "", ""))[0]
        self.kind_pill.setObjectName("PillAccent")
        self._repolish(self.kind_pill)
        self.kind_pill.setText(label)
        self.kind_pill.setVisible(True)

        # Keep card height steady while switching styles so the window never collapses and bounces.
        if in_place_switch and had_text and prev_result_h > 48:
            self.result_box.setMinimumHeight(prev_result_h)
        else:
            self.result_box.setMinimumHeight(0)
            self.translation_label.setTextFormat(Qt.TextFormat.PlainText)
            self.translation_label.setText(
                f"正在切换为「{label}」风格…" if in_place_switch else "正在润色表达…"
            )
            apply_text_density(self.translation_label, "", "sentence")
        self.diff_toggle_chip.setVisible(False)
        self.translation_label.setToolTip("")
        self._set_result_loading(True)
        self._set_status_style(error=False)
        self.status_label.setText(f"正在以「{label}」重写…")
        self.retry_button.setVisible(False)
        self.engine_switch_button.setVisible(False)
        self.mode_switch_button.setIcon(icon("sparkle", theme.INK_SOFT, 16))
        self.mode_switch_button.setText("译文")
        self.mode_switch_button.setVisible(in_place_switch)
        self.replace_button.setVisible(True)
        self.replace_button.setEnabled(False)
        self.copy_button.setVisible(False)
        self.save_button.setVisible(True)
        self.save_button.setEnabled(False)
        self.save_button.setIcon(icon("copy", theme.CREAM, 17))
        self.save_button.setText("生成中…")
        self.context_box.setVisible(False)
        self._sync_text_bounds(keep_result_min=(in_place_switch and had_text))
        self._show_or_morph(relocate=relocate, keep_height=in_place_switch, animate_resize=not in_place_switch)

    def present_polish_delta(self, partial: str) -> None:
        if self._mode != "polish" or not self.isVisible() or self._closing:
            return
        self._set_result_loading(False)
        clipped = _clip(partial, 3000)
        self.translation_label.setTextFormat(Qt.TextFormat.PlainText)
        self.translation_label.setText(clipped)
        apply_text_density(self.translation_label, clipped, "sentence")
        self._sync_text_bounds(keep_result_min=True)
        if self.layout():
            self.layout().activate()
        needed = max(140, self.sizeHint().height())
        if needed > self.height():
            self._apply_settled_height(needed)

    def present_polished(
        self,
        captured: CapturedSelection,
        result: PolishResult,
        *,
        instant_switch: bool = False,
        polish_source: str = "",
        polish_effective: str = "",
    ) -> None:
        self._burst_token += 1
        already_visible = self.isVisible() and not self._closing
        self._closing = False
        self._mode = "polish"
        self._captured = captured
        self._polish_result = result
        self._pulse_delay.stop()
        self._apply_reading_order(False)
        self._apply_width("sentence")
        inferred_effective = polish_effective or (
            "cloud" if "cloud" in (result.provider or "").lower() else self._polish_effective
        )
        self._reset_session_polish_if_needed(result.source or captured.text, inferred_effective)
        self._polish_results[result.style] = result
        self._saved = False
        if already_visible:
            self._passive = False
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        else:
            self._set_passive(False)
        self.result_box.setMinimumHeight(0)
        self._set_result_loading(False)
        self._sync_style_chips(result.style)
        source = result.source or captured.text or ""
        self.from_label.set_full_text(f"表达润色 · {captured.app_name or '划词'}")
        self.source_label.setText(_clip(source, 1200))
        self.source_label.setToolTip(source if len(source) > 1200 else "")
        apply_text_density(self.source_label, source, captured.kind)
        self.style_bar.setVisible(True)
        self.engine_bar.setVisible(False)
        inferred_effective = polish_effective or (
            "cloud" if "cloud" in (result.provider or "").lower() else self._polish_effective
        )
        self._sync_polish_controls(polish_source or self._polish_source, inferred_effective)
        self.provider_chip.setVisible(True)
        self.diff_toggle_chip.setVisible(True)
        self.style_pulse.setVisible(True)
        self.style_pulse.flash_done()
        self.phonetic_label.setVisible(False)
        self.kind_pill.setObjectName("PillAccent")
        self._repolish(self.kind_pill)
        self.kind_pill.setText(result.style_label)
        self.kind_pill.setVisible(True)
        self._apply_polish_result_text()
        fallback_model = "云端模型" if inferred_effective == "cloud" else "本地模型"
        short_model = result.provider.split("/")[-1].split(":")[0] if result.provider else fallback_model
        self._set_status_style(error=False)
        cache_note = " · 已缓存" if instant_switch else ""
        status_text = f"{short_model}{cache_note}"
        self.status_label.setText(status_text)
        self.status_label.setToolTip(f"{status_text} · Ctrl+Enter 复制")
        self.retry_button.setVisible(False)
        self.engine_switch_button.setVisible(False)
        self.mode_switch_button.setIcon(icon("sparkle", theme.INK_SOFT, 16))
        self.mode_switch_button.setText("译文")
        self.mode_switch_button.setToolTip("切换回划词翻译结果")
        self.mode_switch_button.setVisible(True)
        self.replace_button.setVisible(True)
        self.replace_button.setEnabled(True)
        self.replace_button.setToolTip(
            f"直接替换「{captured.app_name or '原窗口'}」中的选中原文"
            if captured.editable
            else "尝试替换原文（若当前界面不可编辑会弹窗提醒）"
        )
        self.copy_button.setVisible(False)
        self.save_button.setVisible(True)
        self.save_button.setEnabled(True)
        self.save_button.setIcon(icon("copy", theme.CREAM, 17))
        self.save_button.setText("复制结果")
        self.context_box.setVisible(False)
        self._sync_text_bounds()
        self._show_or_morph(animate_resize=False)

    def _apply_polish_result_text(self) -> None:
        if not self._polish_result:
            return
        source = self._polish_result.source or (self._captured.text if self._captured else "") or ""
        polished = self._polish_result.polished or ""
        if self._show_polish_diff and source.strip():
            self.translation_label.setTextFormat(Qt.TextFormat.RichText)
            self.translation_label.setText(
                render_polish_diff_html(_clip(source, 1200), _clip(polished, 3000))
            )
        else:
            self.translation_label.setTextFormat(Qt.TextFormat.PlainText)
            self.translation_label.setText(_clip(polished, 3000))
        self.translation_label.setToolTip(polished if len(polished) > 3000 else "")
        apply_text_density(self.translation_label, polished, "sentence")

    def _on_diff_toggled(self, checked: bool) -> None:
        self._show_polish_diff = bool(checked)
        if self._mode == "polish" and self._polish_result:
            self._apply_polish_result_text()
            self._sync_text_bounds()
            self._show_or_morph(animate_resize=False)

    def present_error(
        self,
        captured: CapturedSelection,
        message: str,
        detail: str = "",
        *,
        mode: str = "translate",
        engine_mode: str = "mymemory",
        allow_engine_switch: bool = True,
        polish_source: str = "",
        polish_effective: str = "",
    ) -> None:
        self._burst_token += 1
        self._closing = False
        self._mode = mode if mode in {"translate", "polish"} else "translate"
        self._captured = captured
        self._result = None
        self._polish_result = None
        self._saved = False
        self._set_passive(False)
        self.result_box.setMinimumHeight(0)
        self._set_result_loading(False)
        self._pulse_delay.stop()
        self.style_pulse.stop()
        self.style_pulse.setVisible(True)
        self._apply_reading_order(False)
        self._apply_width("sentence")
        self.from_label.set_full_text("表达润色" if self._mode == "polish" else (captured.app_name or "屏幕取词"))
        self.source_label.setText(_clip(captured.text, 1200))
        apply_text_density(self.source_label, captured.text, captured.kind)
        is_tr_switch = self._mode == "translate" and bool(allow_engine_switch)
        self.style_bar.setVisible(self._mode == "polish")
        if self._mode == "polish":
            self._sync_polish_controls(
                polish_source or self._polish_source,
                polish_effective or self._polish_effective,
            )
            self.engine_bar.setVisible(False)
            self.provider_chip.setVisible(True)
        else:
            self._sync_engine_controls(engine_mode)
            self.engine_bar.setVisible(is_tr_switch)
            self.provider_chip.setVisible(is_tr_switch)
            self.kind_pill.setVisible(False)
        self.diff_toggle_chip.setVisible(False)
        self.phonetic_label.setVisible(False)
        err_kind = classify_error(message, detail)
        err_title = ERROR_TITLES.get(err_kind, ERROR_TITLES["service"])
        self.translation_label.setTextFormat(Qt.TextFormat.RichText)
        self.translation_label.setText(
            f'<div style="color:{theme.DANGER}; font-weight:600; font-size:{theme.FONT_READING}px;">'
            f"{html.escape(err_title)}</div>"
            f'<div style="color:{theme.INK_SOFT}; font-size:{theme.FONT_SECONDARY}px; margin-top:4px;">'
            f"{html.escape(message)}</div>"
        )
        self.translation_label.setToolTip(detail or message)
        apply_text_density(self.translation_label, message, "sentence")
        self._set_status_style(error=True)
        if self._mode == "polish":
            error_target = polish_effective or self._polish_effective
            if "还没有填写" in message or "未填写" in message:
                polish_hint = "请先到设置中完善接口地址、API Key 和模型名称"
            elif error_target == "cloud":
                polish_hint = "请检查云端 API Key、网络连接与账户额度，或点右上角切换本地模型"
            else:
                polish_hint = "请检查本地大模型服务，或点右上角切换云端模型"
        elif err_kind == "offline" and captured.kind == "word":
            polish_hint = "离线词典未收录，联网后重试或切换翻译源"
        else:
            polish_hint = "点选上方标签可直接切换翻译源" if is_tr_switch else "可重新框选图片区域后再试"
        self.status_label.setText(polish_hint)
        self.status_label.setToolTip(f"{polish_hint}\n{message}")
        self.retry_button.setVisible(True)
        self.engine_switch_button.setVisible(is_tr_switch)
        self.replace_button.setVisible(False)
        self.copy_button.setVisible(self._mode != "polish")
        if self._mode == "polish":
            self.mode_switch_button.setIcon(icon("sparkle", theme.INK_SOFT, 16))
            self.mode_switch_button.setText("译文")
            self.mode_switch_button.setVisible(True)
        else:
            self.mode_switch_button.setVisible(False)
        self.save_button.setVisible(False)
        self._set_context(
            "" if self._mode == "polish" else captured.context,
            captured.text,
        )
        self._sync_text_bounds()
        self._show_or_morph()

    def mark_saved(self, entry: dict[str, Any], is_new: bool, lookup_count: int) -> None:
        if self._mode != "translate":
            return
        self._saved = True
        self.save_button.setEnabled(False)
        self.save_button.setText("已收藏")
        self._set_status_style(error=False)
        if is_new:
            self.status_label.setText("已收藏 · 10 分钟后复习")
        else:
            self.status_label.setText(f"已在生词本 · 第 {lookup_count} 次遇见")
        self._schedule_save_burst()

    def _schedule_save_burst(self) -> None:
        if not self.isVisible() or self._closing:
            return
        token = self._burst_token

        def _emit_burst() -> None:
            if token != self._burst_token or not self.isVisible() or self._closing:
                return
            if self._mode == "translate" and not self._saved:
                return
            if self.layout():
                self.layout().activate()
            center = self.save_button.mapTo(self, self.save_button.rect().center())
            burst(self, center, count=12)

        running_anim = None
        for attr in ("_geo_anim", "_fade_group"):
            anim = getattr(self, attr, None)
            try:
                if anim is not None and anim.state() == QAbstractAnimation.State.Running:
                    running_anim = anim
                    break
            except RuntimeError:
                pass
        if running_anim is not None:
            running_anim.finished.connect(lambda: QTimer.singleShot(0, _emit_burst))
        else:
            QTimer.singleShot(0, _emit_burst)

    def _set_context(self, context: str, selection: str = "") -> None:
        raw = " ".join((context or "").split())
        if not raw:
            self.context_label.setText("")
            self.context_label.setToolTip("")
            self.context_box.setVisible(False)
            return
        limit = 320
        if len(raw) <= limit:
            text = raw
        else:
            sel = " ".join((selection or "").split())
            idx = raw.find(sel) if sel else -1
            if idx >= 0:
                # Keep the selected sentence visible inside the preview instead of
                # showing only the left-hand padding and clipping it off-screen.
                lead = min(90, max(30, idx))
                start = max(0, idx - lead)
                if start > 0 and raw[start - 1] != " ":
                    word_start = raw.find(" ", start, idx)
                    start = word_start + 1 if word_start >= 0 else idx
                end = min(len(raw), start + limit)
                if end < len(raw) and raw[end] != " ":
                    word_end = raw.rfind(" ", start, end)
                    if word_end > idx + len(sel):
                        end = word_end
                text = ("…" if start > 0 else "") + raw[start:end].strip() + ("…" if end < len(raw) else "")
            else:
                cut = raw.rfind(" ", 0, limit - 1)
                text = raw[: (cut if cut > limit // 2 else limit - 1)].rstrip() + "…"
        self.context_label.setText(text)
        self.context_label.setToolTip(raw if len(raw) > len(text) else "")
        self.context_box.setVisible(bool(text))

    def _set_status_style(self, *, error: bool) -> None:
        if self._status_error == error:
            return
        self._status_error = error
        self.status_label.setObjectName("PopupStatusError" if error else "PopupStatus")
        self._repolish(self.status_label)

    def _repolish(self, widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _select_polish_style(self, style_key: str) -> None:
        if style_key not in POLISH_STYLES:
            return
        if self._mode == "polish" and self._polish_result and self._polish_result.style == style_key:
            self._sync_style_chips(style_key)
            return
        self._sync_style_chips(style_key)
        if self._captured:
            self.polish_requested.emit(self._polish_style)

    def _switch_mode(self) -> None:
        if not self._captured:
            return
        if self._mode == "polish":
            self.translate_current_requested.emit()
        else:
            self.polish_requested.emit(self._polish_style)

    def _primary_action(self) -> None:
        if self._mode == "polish":
            self._copy(celebrate=True)
        else:
            self._request_save()

    def _request_save(self) -> None:
        if self._result and not self._saved:
            self.save_requested.emit()

    def _copy(self, celebrate: bool = False) -> None:
        text = ""
        if self._mode == "polish" and self._polish_result:
            text = self._polish_result.polished
        elif self._result:
            text = self._result.translation
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.status_label.setText("润色结果已复制到剪贴板" if self._mode == "polish" else "译文已复制到剪贴板")
        if self._mode == "polish":
            self.save_button.setText("已复制")
            if celebrate:
                self._schedule_save_burst()

    def _speak(self) -> None:
        if not self._captured:
            return
        text = self._captured.text or (self._result.source if self._result else "")
        if text:
            self.speak_requested.emit(text, self._captured.language)

    def _set_pinned(self, value: bool) -> None:
        self._pinned = bool(value)
        self.pin_button.setIcon(icon("pin", theme.ACCENT if self._pinned else theme.INK_SOFT, 17))
        self.pin_button.setToolTip("已钉住，点击取消" if self._pinned else "钉住，不随点击外部关闭")
        if self._pinned:
            self._outside_timer.stop()
        elif self.isVisible() and not self._closing and not self._passive:
            self._start_outside_watch()

    # ------------------------------------------------------------------ window
    def _set_passive(self, passive: bool) -> None:
        if self._passive == passive:
            return
        self._passive = passive
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, passive)

    def _target_geometry(self, anchor: QPoint) -> QRect:
        width = self.width()
        if self.layout():
            self.layout().activate()
        height = max(140, self.sizeHint().height())
        screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        if not screen:
            return QRect(anchor.x() + 14, anchor.y() + 18, width, height)
        geo = screen.availableGeometry()
        width = min(width, max(200, geo.width() - 8))
        height = min(height, max(120, geo.height() - 8))
        x = anchor.x() + 14
        y = anchor.y() + 18
        if x + width > geo.right():
            x = anchor.x() - width - 14
        max_x = max(geo.left() + 4, geo.right() - width - 4)
        x = max(geo.left() + 4, min(x, max_x))
        if y + height > geo.bottom():
            y = anchor.y() - height - 14
        max_y = max(geo.top() + 4, geo.bottom() - height - 4)
        y = max(geo.top() + 4, min(y, max_y))
        return QRect(x, y, width, height)

    def _apply_settled_height(self, height: int) -> None:
        width = self.width()
        x, y = self.x(), self.y()
        screen = QGuiApplication.screenAt(QPoint(x + width // 2, y + 30)) or QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            if y + height > geo.bottom() - 4:
                y = max(geo.top() + 4, geo.bottom() - height - 4)
            if x + width > geo.right() - 4:
                x = max(geo.left() + 4, geo.right() - width - 4)
        target_rect = QRect(x, y, width, height)
        if self.geometry() != target_rect:
            self.setGeometry(target_rect)

    def _show_or_morph(
        self,
        *,
        relocate: bool = False,
        keep_height: bool = False,
        animate_resize: bool = True,
    ) -> None:
        already_visible = self.isVisible() and not self._closing
        self._closing = False
        stop_anim(self, "_fade_out_group")

        if not already_visible:
            self._anchor_pos = QCursor.pos()
            rect = self._target_geometry(self._anchor_pos)
            self.setGeometry(rect)
            fade_in_window(self, duration=theme.MOTION_BASE, slide=4)
            if not self._passive:
                self.activateWindow()
                self._start_outside_watch()
            return

        stop_anim(self, "_fade_group")
        if relocate:
            self._anchor_pos = QCursor.pos()
            target_rect = self._target_geometry(self._anchor_pos)
        else:
            if self.layout():
                self.layout().activate()
            width = self.width()
            height = max(140, self.sizeHint().height())
            if keep_height:
                height = max(height, self.height())
            x, y = self.x(), self.y()
            screen = QGuiApplication.screenAt(QPoint(x + width // 2, y + 30)) or QGuiApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                if y + height > geo.bottom() - 4:
                    y = max(geo.top() + 4, geo.bottom() - height - 4)
                if x + width > geo.right() - 4:
                    x = max(geo.left() + 4, geo.right() - width - 4)
            target_rect = QRect(x, y, width, height)
        self.setWindowOpacity(1.0)
        if animate_resize:
            animate_window_geometry(self, target_rect, duration=theme.MOTION_BASE)
        else:
            stop_anim(self, "_geo_anim")
            if self.geometry() != target_rect:
                self.setGeometry(target_rect)
        self.raise_()
        if not self._passive:
            self.activateWindow()
            self._start_outside_watch()

    def dismiss(self, animated: bool = False) -> None:
        self._outside_timer.stop()
        stop_anim(self, "_fade_group")
        stop_anim(self, "_geo_anim")
        if animated and self.isVisible() and not self._closing:
            self._closing = True

            def _finish() -> None:
                if not self._closing:
                    return
                self._finish_hide()

            fade_out_window(self, duration=theme.MOTION_FAST, on_finished=_finish)
            return
        self._finish_hide()

    def _finish_hide(self) -> None:
        self._burst_token += 1
        self._outside_timer.stop()
        self._pulse_delay.stop()
        self.style_pulse.stop()
        self.source_label.setMinimumHeight(0)
        self.translation_label.setMinimumHeight(0)
        self.context_label.setMinimumHeight(0)
        self.result_box.setMinimumHeight(0)
        self.setMinimumHeight(0)
        stop_anim(self, "_fade_out_group")
        stop_anim(self, "_fade_group")
        stop_anim(self, "_geo_anim")
        for particle in self.findChildren(ParticleBurst):
            particle.deleteLater()
        self._closing = False
        self._modal_guard = False
        self._drag_origin = None
        self._anchor_pos = None
        self._passive = False
        self._pinned = False
        self._mode = "translate"
        self._engine_mode = "mymemory"
        self._polish_result = None
        self._polish_results.clear()
        self._polish_source_key = ()
        self._show_polish_diff = True
        self.engine_bar.setVisible(False)
        self.provider_chip.setVisible(False)
        self.diff_toggle_chip.blockSignals(True)
        self.diff_toggle_chip.setChecked(True)
        self.diff_toggle_chip.blockSignals(False)
        self.translation_label.setText("")
        self.translation_label.setTextFormat(Qt.TextFormat.PlainText)
        self.pin_button.blockSignals(True)
        self.pin_button.setChecked(False)
        self.pin_button.blockSignals(False)
        self.pin_button.setIcon(icon("pin", theme.INK_SOFT, 17))
        self.pin_button.setToolTip("钉住，不随点击外部关闭")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.hide()
        self.setWindowOpacity(1.0)
        self.dismissed.emit()

    def _start_outside_watch(self) -> None:
        if self._pinned or self._passive or self._closing or self._modal_guard or not self.isVisible():
            self._outside_timer.stop()
            return
        self._shown_at = time.monotonic()
        user32 = ctypes.windll.user32
        self._initial_fg_hwnd = int(user32.GetForegroundWindow())
        self._prev_lbtn = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
        self._prev_rbtn = bool(user32.GetAsyncKeyState(0x02) & 0x8000)
        if not self._outside_timer.isActive():
            self._outside_timer.start()

    def _handle_outside_click(self, global_pos: QPoint) -> bool:
        if not self.isVisible() or self._pinned or self._closing or self._modal_guard:
            return False
        if self.frameGeometry().contains(global_pos):
            return False
        self.dismiss(animated=True)
        return True

    def _poll_outside_dismiss(self) -> None:
        if not self.isVisible() or self._pinned or self._passive or self._closing or self._modal_guard:
            self._outside_timer.stop()
            return
        user32 = ctypes.windll.user32
        l_state = int(user32.GetAsyncKeyState(0x01))
        r_state = int(user32.GetAsyncKeyState(0x02))
        l_down = bool(l_state & 0x8000)
        r_down = bool(r_state & 0x8000)
        if time.monotonic() - self._shown_at < 0.26:
            self._prev_lbtn = l_down
            self._prev_rbtn = r_down
            return
        l_pressed = (l_down and not self._prev_lbtn) or bool(l_state & 0x0001)
        r_pressed = (r_down and not self._prev_rbtn) or bool(r_state & 0x0001)
        self._prev_lbtn = l_down
        self._prev_rbtn = r_down
        if l_pressed or r_pressed:
            if self._handle_outside_click(QCursor.pos()):
                return
        fg_hwnd = int(user32.GetForegroundWindow())
        if fg_hwnd and fg_hwnd != self._initial_fg_hwnd and not is_own_window(fg_hwnd):
            self.dismiss(animated=True)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if isinstance(child, QLabel) and (
                child.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
            ):
                super().mousePressEvent(event)
                return
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_origin)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None:
            self._drag_origin = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss(animated=True)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._primary_action()
            return
        super().keyPressEvent(event)


class ReviewPopup(QWidget):
    rated = Signal(int, str)
    speak_requested = Signal(str, str)
    dismissed = Signal()
    dismiss_all_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(_FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle("拾词 · 温故")
        self.setFixedWidth(438)
        self._entry: dict[str, Any] | None = None
        self._index = 0
        self._total = 0
        self._drag_origin: QPoint | None = None
        self._closing = False
        self._rating_anim: QAbstractAnimation | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(theme.SPACE_M, theme.SPACE_S, theme.SPACE_M, theme.SPACE_M + 2)
        self._card = QFrame()
        self._card.setObjectName("ReviewCard")
        outer.addWidget(self._card)
        layout = QVBoxLayout(self._card)
        layout.setContentsMargins(theme.SPACE_L, theme.SPACE_M, theme.SPACE_L, theme.SPACE_M + 2)
        layout.setSpacing(theme.SPACE_S)

        header = QHBoxLayout()
        header.setSpacing(6)
        brand = QLabel()
        brand.setPixmap(logo_pixmap(18))
        header.addWidget(brand)
        kicker = QLabel("拾词 · 温故")
        kicker.setObjectName("PopupKicker")
        header.addWidget(kicker)
        header.addStretch(1)
        self.counter_label = QLabel("1 / 5")
        self.counter_label.setObjectName("Faint")
        header.addWidget(self.counter_label)
        header.addSpacing(theme.SPACE_S)
        self.clear_all_button = make_button("收起全部", "link")
        self.clear_all_button.setToolTip("收起桌面上所有落词")
        self.clear_all_button.clicked.connect(self.dismiss_all_requested)
        header.addWidget(self.clear_all_button)
        self.speak_button = icon_button("speaker", "朗读", size=16)
        self.speak_button.clicked.connect(self._speak)
        header.addWidget(self.speak_button)
        self.close_button = icon_button("close", "收起卡片", size=16)
        self.close_button.clicked.connect(lambda _checked=False: self.dismiss())
        header.addWidget(self.close_button)
        layout.addLayout(header)

        self.progress = QProgressBar()
        self.progress.setObjectName("ReviewProgress")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.word_label = QLabel()
        self.word_label.setObjectName("ReviewWord")
        self.word_label.setWordWrap(True)
        self.word_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.word_label)
        self.phonetic_label = QLabel()
        self.phonetic_label.setObjectName("Phonetic")
        layout.addWidget(self.phonetic_label)

        self.context_box = QFrame()
        self.context_box.setObjectName("ContextBox")
        context_layout = QHBoxLayout(self.context_box)
        context_layout.setContentsMargins(10, 7, 10, 7)
        self.context_label = QLabel()
        self.context_label.setObjectName("PopupContext")
        self.context_label.setWordWrap(True)
        context_layout.addWidget(self.context_label)
        layout.addWidget(self.context_box)

        self.question_box = QWidget()
        question_layout = QVBoxLayout(self.question_box)
        question_layout.setContentsMargins(0, 6, 0, 0)
        question_layout.setSpacing(8)
        hint = QLabel("先在心里回想它的意思，再翻面。")
        hint.setObjectName("ReviewHint")
        question_layout.addWidget(hint)
        reveal = make_button("显示释义", "primary", icon_name="eye")
        reveal.clicked.connect(self.reveal)
        question_layout.addWidget(reveal, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.question_box)

        self.answer_box = QWidget()
        answer_layout = QVBoxLayout(self.answer_box)
        answer_layout.setContentsMargins(0, 2, 0, 0)
        answer_layout.setSpacing(10)
        self.translation_label = QLabel()
        self.translation_label.setObjectName("ReviewTranslation")
        self.translation_label.setWordWrap(True)
        self.translation_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        answer_layout.addWidget(self.translation_label)
        self.source_meta = QLabel("")
        self.source_meta.setObjectName("Faint")
        answer_layout.addWidget(self.source_meta)
        answer_layout.addSpacing(2)
        question = QLabel("刚才想起来了吗？")
        question.setObjectName("ReviewHint")
        answer_layout.addWidget(question)
        rating_row = QHBoxLayout()
        rating_row.setSpacing(theme.SPACE_S)
        self.forgot_button = make_button("忘了  1", "danger")
        self.forgot_button.clicked.connect(lambda _checked=False: self._rate("forgot"))
        self.fuzzy_button = make_button("模糊  2", "ghost")
        self.fuzzy_button.clicked.connect(lambda _checked=False: self._rate("fuzzy"))
        self.know_button = make_button("认识  3", "primary")
        self.know_button.clicked.connect(lambda _checked=False: self._rate("know"))
        for button in (self.forgot_button, self.fuzzy_button, self.know_button):
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            rating_row.addWidget(button, 1)
        answer_layout.addLayout(rating_row)
        self.answer_box.setVisible(False)
        layout.addWidget(self.answer_box)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        _paint_card_shadow(painter, self._card, float(theme.RADIUS_L))
        painter.end()

    def set_entry(self, entry: dict[str, Any], index: int, total: int) -> None:
        self._entry = entry
        self._index = index
        self._total = max(1, total)
        shown_step = min(self._total, max(1, index + 1))
        self.counter_label.setText(f"{shown_step} / {self._total}")
        self.progress.setRange(0, self._total)
        self.progress.setValue(shown_step)
        word_text = str(entry.get("text", ""))
        kind_text = str(entry.get("kind") or "")
        self.word_label.setText(word_text)
        apply_text_density(self.word_label, word_text, kind_text)
        phonetic = str(entry.get("phonetic") or "").strip("/ ")
        self.phonetic_label.setText(f"/{phonetic}/" if phonetic else "")
        self.phonetic_label.setVisible(bool(phonetic))
        context = _clip(str(entry.get("latest_context") or ""), 260)
        self.context_label.setText(context)
        self.context_box.setVisible(bool(context))
        tr_text = str(entry.get("translation", ""))
        senses_html: str | None = None
        if kind_text in {"word", "phrase"}:
            senses = parse_word_senses(tr_text)
            if has_pos(senses):
                senses_html = render_senses_html(senses, theme.MUTED, theme.INK)
        if senses_html:
            self.translation_label.setTextFormat(Qt.TextFormat.RichText)
            self.translation_label.setText(senses_html)
        else:
            self.translation_label.setTextFormat(Qt.TextFormat.PlainText)
            self.translation_label.setText(tr_text)
        apply_text_density(self.translation_label, tr_text, kind_text)
        meta_bits = []
        if entry.get("latest_source_app"):
            meta_bits.append(str(entry["latest_source_app"]))
        if entry.get("updated_at"):
            meta_bits.append(human_time(str(entry["updated_at"])))
        if int(entry.get("lookup_count") or 1) > 1:
            meta_bits.append(f"第 {entry['lookup_count']} 次遇见")
        self.source_meta.setText("  ·  ".join(meta_bits))
        self.question_box.setVisible(True)
        self.answer_box.setVisible(False)

    def reveal(self) -> None:
        self.question_box.setVisible(False)
        self.answer_box.setVisible(True)
        self.adjustSize()
        fade_in_widget(self.answer_box, duration=135, start=0.2)

    def _rate(self, rating: str) -> None:
        if self._entry:
            self.rated.emit(int(self._entry["id"]), rating)

    def _speak(self) -> None:
        if not self._entry:
            return
        text = str(self._entry.get("text") or "")
        if text:
            language = "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in text) else "en"
            self.speak_requested.emit(text, language)

    def show_at_side(self) -> None:
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if not screen:
            self.show()
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.width() - 30
        y = geo.top() + max(40, int(geo.height() * 0.26))
        self.move(x, y)
        fade_in_window(self, duration=theme.MOTION_BASE, slide=6)

    def show_at_bubble(self, anchor: QPoint, bubble_rect: QRect | None = None) -> None:
        """Place the revealed answer card beside a word bubble without overlapping it."""
        stop_anim(self, "_rating_anim")
        stop_anim(self, "_fade_out_group")
        self._closing = False
        self.setWindowOpacity(1.0)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        if self.layout():
            self.layout().activate()
        width = self.width()
        height = max(180, self.sizeHint().height())
        ref_point = bubble_rect.center() if bubble_rect is not None else anchor
        screen = QGuiApplication.screenAt(ref_point) or QGuiApplication.primaryScreen()
        if not screen:
            target = QRect(anchor.x(), anchor.y(), width, height)
        else:
            geo = screen.availableGeometry()
            if bubble_rect is not None:
                # Place the popup to the inner side of the corner bubble so they never overlap
                # and the bubble never intercepts clicks on the popup's close button.
                on_right_half = bubble_rect.center().x() >= geo.center().x()
                if on_right_half:
                    x = bubble_rect.left() - width - 10
                    if x < geo.left() + 12:
                        x = bubble_rect.right() + 10
                else:
                    x = bubble_rect.right() + 10
                    if x + width > geo.right() - 12:
                        x = bubble_rect.left() - width - 10
                y = bubble_rect.center().y() - height // 2
            else:
                x = anchor.x() - width // 2
                y = anchor.y() + 18
                if y + height > geo.bottom() - 16:
                    y = anchor.y() - height - 18
            x = max(geo.left() + 14, min(x, geo.right() - width - 14))
            y = max(geo.top() + 14, min(y, geo.bottom() - height - 14))
            target = QRect(x, y, width, height)

        if self.isVisible():
            stop_anim(self, "_fade_group")
            self.setWindowOpacity(1.0)
            animate_window_geometry(self, target, duration=160)
        else:
            self.setGeometry(target)
            fade_in_window(self, duration=theme.MOTION_BASE, slide=6)
        self.raise_()
        self.activateWindow()

    def animate_rating_dismiss(self, rating: str) -> None:
        """Play a pixel-level disintegration effect on the review card and hide it cleanly."""
        stop_anim(self, "_rating_anim")
        stop_anim(self, "_fade_group")
        stop_anim(self, "_geo_anim")
        if not self.isVisible():
            return
        self._closing = True
        dissolve_widget(self, rating)
        self._closing = False
        self._drag_origin = None
        for particle in self.findChildren(ParticleBurst):
            particle.deleteLater()
        self.hide()
        self.setWindowOpacity(1.0)

    def dismiss(self) -> None:
        self._drag_origin = None
        self._closing = False
        stop_anim(self, "_rating_anim")
        stop_anim(self, "_fade_out_group")
        stop_anim(self, "_fade_group")
        stop_anim(self, "_geo_anim")
        for particle in self.findChildren(ParticleBurst):
            particle.deleteLater()
        self.hide()
        self.setWindowOpacity(1.0)
        self.dismissed.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if isinstance(child, QPushButton) or (
                isinstance(child, QLabel)
                and (child.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse)
            ):
                super().mousePressEvent(event)
                return
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_origin)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None:
            self._drag_origin = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
            return
        if event.key() == Qt.Key.Key_Space and self.answer_box.isHidden():
            self.reveal()
            return
        if not self.answer_box.isHidden() and event.key() in (
            Qt.Key.Key_1,
            Qt.Key.Key_2,
            Qt.Key.Key_3,
        ):
            self._rate({"1": "forgot", "2": "fuzzy", "3": "know"}[event.text()])
            return
        super().keyPressEvent(event)


class ReviewBubble(QWidget):
    """A small clickable word that drifts down over the desktop."""

    clicked = Signal(int, QPoint)
    dismiss_requested = Signal(int)
    dismiss_all_requested = Signal()

    def __init__(self, entry: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(_FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle("拾词 · 温故词块")
        self.entry = entry
        self._anim: QAbstractAnimation | None = None
        self._dismissing = False

        text = str(entry.get("text", ""))
        width = max(150, min(260, 92 + len(text) * 8))
        self.setFixedWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 16)
        self.card = QFrame()
        self.card.setObjectName("ReviewBubbleCard")
        self.card.setProperty("hover", False)
        outer.addWidget(self.card)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(15, 11, 15, 12)
        card_layout.setSpacing(2)
        self.word_label = QLabel(text)
        self.word_label.setObjectName("ReviewBubbleWord")
        self.word_label.setWordWrap(True)
        self.word_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.word_label)
        hint = QLabel("点击翻面 · 右键收起")
        hint.setObjectName("ReviewBubbleHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(hint)
        for child in self.findChildren(QWidget):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.adjustSize()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        _paint_card_shadow(painter, self.card, float(theme.RADIUS_L), layers=4)
        painter.end()

    def start_fall(self, start: QPoint, target: QPoint, duration: int = 520) -> None:
        self.stop_anim()
        if reduced_motion():
            self.move(target)
            self.setWindowOpacity(1.0)
            self.show()
            self.raise_()
            return
        self.move(start)
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        position = QPropertyAnimation(self, b"pos", self)
        position.setStartValue(start)
        position.setEndValue(target)
        position.setDuration(duration)
        position.setEasingCurve(QEasingCurve.Type.OutCubic)
        opacity = QPropertyAnimation(self, b"windowOpacity", self)
        opacity.setStartValue(0.0)
        opacity.setEndValue(1.0)
        opacity.setDuration(min(260, duration))
        group = QParallelAnimationGroup(self)
        group.addAnimation(position)
        group.addAnimation(opacity)
        group.finished.connect(lambda: self.setWindowOpacity(1.0))
        self._anim = group
        group.start()

    def stop_anim(self) -> None:
        if self._anim is not None:
            try:
                self._anim.stop()
            except RuntimeError:
                pass
            self._anim = None

    def set_rating_style(self, rating: str | None) -> None:
        self.card.setProperty("rating", rating or "")
        self.card.style().unpolish(self.card)
        self.card.style().polish(self.card)

    def dismiss_with_rating(self, rating: str | None = None, *, on_finished=None) -> None:
        """Animate the bubble out with pixel disintegration or gentle fade."""
        if self._dismissing:
            return
        self._dismissing = True
        self.stop_anim()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        if rating in {"know", "fuzzy", "forgot"}:
            self.set_rating_style(rating)
            if self.isVisible():
                dissolve_widget(self, rating)
            if on_finished:
                on_finished()
            self.hide()
            self.close()
            self.deleteLater()
            return

        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setStartValue(float(self.windowOpacity()))
        fade.setEndValue(0.0)
        fade.setDuration(160)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _cleanup() -> None:
            if on_finished:
                on_finished()
            self.close()
            self.deleteLater()

        fade.finished.connect(_cleanup)
        self._anim = fade
        fade.start()

    def enterEvent(self, event) -> None:  # noqa: N802
        self.card.setProperty("hover", True)
        self.card.style().unpolish(self.card)
        self.card.style().polish(self.card)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.card.setProperty("hover", False)
        self.card.style().unpolish(self.card)
        self.card.style().polish(self.card)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._dismissing:
            return
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._dismissing:
            return
        if self.rect().contains(event.position().toPoint()):
            entry_id = int(self.entry.get("id") or 0)
            if event.button() == Qt.MouseButton.LeftButton:
                self.stop_anim()
                self.setWindowOpacity(1.0)
                self.clicked.emit(entry_id, self.mapToGlobal(QPoint(self.width() // 2, self.height())))
                event.accept()
                return
            if event.button() == Qt.MouseButton.RightButton:
                self.stop_anim()
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    self.dismiss_all_requested.emit()
                else:
                    self.dismiss_requested.emit(entry_id)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        event.accept()


class ReviewRain(QObject):
    """Manages a handful of independently falling review words."""

    bubble_clicked = Signal(int, QPoint)
    bubble_dismissed = Signal(int)
    all_dismissed = Signal()
    finished = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._bubbles: dict[int, ReviewBubble] = {}
        self._placed_rects: list[QRect] = []
        self._avoid_rect: QRect | None = None
        self._generation = 0

    def count(self) -> int:
        return len(self._bubbles)

    def bubble_rect(self, entry_id: int) -> QRect | None:
        bubble = self._bubbles.get(int(entry_id))
        if bubble is None:
            return None
        return bubble.frameGeometry()

    def stop_bubble_anim(self, entry_id: int) -> None:
        bubble = self._bubbles.get(int(entry_id))
        if bubble is not None:
            bubble.stop_anim()
            bubble.setWindowOpacity(1.0)

    def show_entries(self, entries: list[dict[str, Any]], *, avoid_rect: QRect | None = None) -> None:
        self.clear()
        self._avoid_rect = avoid_rect
        self._generation += 1
        generation = self._generation
        for index, entry in enumerate(entries):
            entry_id = int(entry.get("id") or 0)
            if not entry_id:
                continue
            bubble = ReviewBubble(entry)
            bubble.clicked.connect(self._on_bubble_clicked)
            bubble.dismiss_requested.connect(self._on_bubble_dismissed)
            bubble.dismiss_all_requested.connect(self.all_dismissed)
            self._bubbles[entry_id] = bubble
            QTimer.singleShot(
                index * 160,
                lambda b=bubble, g=generation, idx=index: self._drop(b, g, idx),
            )

    def raise_all(self) -> None:
        for bubble in self._bubbles.values():
            bubble.raise_()

    def clear(self) -> None:
        self._generation += 1
        self._placed_rects.clear()
        self._avoid_rect = None
        for bubble in list(self._bubbles.values()):
            bubble.stop_anim()
            bubble.close()
            bubble.deleteLater()
        self._bubbles.clear()

    def remove_bubble(self, entry_id: int, rating: str | None = None) -> None:
        bubble = self._bubbles.pop(int(entry_id), None)
        if not bubble:
            return
        bubble.dismiss_with_rating(rating)
        if not self._bubbles:
            self._placed_rects.clear()
            delay = 440 if rating in {"know", "fuzzy", "forgot"} else 180
            QTimer.singleShot(delay, self.finished.emit)

    def _on_bubble_clicked(self, entry_id: int, anchor: QPoint) -> None:
        self.bubble_clicked.emit(int(entry_id), anchor)

    def _on_bubble_dismissed(self, entry_id: int) -> None:
        self.remove_bubble(entry_id)
        self.bubble_dismissed.emit(int(entry_id))

    def _pick_corner_slot(self, geo: QRect, width: int, height: int, slot_index: int) -> tuple[QPoint, QPoint]:
        """Choose an uncluttered corner/edge position, leaving the screen center clear."""
        margin_x = 24
        margin_top = 24
        margin_bottom = 26
        right_x = max(geo.left() + margin_x, geo.right() - width - margin_x)
        left_x = geo.left() + margin_x
        top_y = geo.top() + margin_top
        bottom_y = max(top_y, geo.bottom() - height - margin_bottom)
        mid_top_y = geo.top() + max(margin_top, min(bottom_y - geo.top(), height + 46))
        mid_low_y = max(top_y, bottom_y - height - 22)

        # Ordered preference: right-side corners first, then left-side corners
        slots = [
            (QPoint(right_x, top_y), QPoint(right_x, geo.top() - height - 24)),
            (QPoint(right_x, mid_top_y), QPoint(right_x, geo.top() - height - 24)),
            (QPoint(right_x, bottom_y), QPoint(geo.right() + 24, bottom_y)),
            (QPoint(left_x, top_y), QPoint(left_x, geo.top() - height - 24)),
            (QPoint(left_x, bottom_y), QPoint(geo.left() - width - 24, bottom_y)),
            (QPoint(right_x, mid_low_y), QPoint(geo.right() + 24, mid_low_y)),
        ]
        rotated = slots[slot_index % len(slots) :] + slots[: slot_index % len(slots)]
        for target, start in rotated:
            jitter_x = random.randint(-4, 4)
            jitter_y = random.randint(-4, 4)
            tx = max(geo.left() + 14, min(target.x() + jitter_x, geo.right() - width - 14))
            ty = max(geo.top() + 14, min(target.y() + jitter_y, geo.bottom() - height - 14))
            candidate = QRect(tx - 10, ty - 8, width + 20, height + 16)
            if self._avoid_rect is not None and candidate.intersects(self._avoid_rect.adjusted(-12, -12, 12, 12)):
                continue
            if any(candidate.intersects(used) for used in self._placed_rects):
                continue
            self._placed_rects.append(candidate)
            return start, QPoint(tx, ty)

        fallback_target, fallback_start = rotated[0]
        self._placed_rects.append(
            QRect(fallback_target.x() - 10, fallback_target.y() - 8, width + 20, height + 16)
        )
        return fallback_start, fallback_target

    def _drop(self, bubble: ReviewBubble, generation: int, slot_index: int = 0) -> None:
        if generation != self._generation or bubble not in self._bubbles.values():
            return
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if not screen:
            screens = QGuiApplication.screens()
            if not screens:
                return
            screen = screens[0]
        geo = screen.availableGeometry()
        bubble.adjustSize()
        width, height = bubble.width(), bubble.height()
        start, target = self._pick_corner_slot(geo, width, height, slot_index)
        bubble.start_fall(start, target, duration=random.randint(420, 620))


class FloatingOrb(QWidget):
    clicked = Signal()
    open_requested = Signal()
    review_requested = Signal()
    ui_review_requested = Signal()
    stop_rain_requested = Signal()
    translate_requested = Signal()
    polish_requested = Signal()
    ocr_requested = Signal()
    hide_requested = Signal()
    pause_hotkeys_toggled = Signal(bool)
    moved = Signal(int, int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowFlags(_FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle("拾词")
        self.setFixedSize(68, 68)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("拾词：单击翻译当前选中文字\n拖动调整位置 · 右键更多")
        self._hover = False
        self._drag_origin: QPoint | None = None
        self._window_origin: QPoint | None = None
        self._moved = False
        self._due = 0
        self._rain_active = False
        self._hotkeys_paused = False

    def set_due_count(self, count: int) -> None:
        self._due = max(0, int(count))
        self.update()

    def set_rain_active(self, active: bool) -> None:
        self._rain_active = bool(active)

    def set_hotkeys_paused(self, paused: bool) -> None:
        self._hotkeys_paused = bool(paused)

    def move_to(self, x: int, y: int) -> None:
        screen = QGuiApplication.screenAt(QPoint(x + 34, y + 34)) or QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = min(max(x, geo.left() + 4), geo.right() - self.width() - 4)
            y = min(max(y, geo.top() + 4), geo.bottom() - self.height() - 4)
        self.move(x, y)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        circle = QRectF(10, 9, 48, 48)
        for i in range(4, 0, -1):
            alpha = max(2, int(14 * ((5 - i) / 4) ** 1.6))
            spread = i * 1.1
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(24, 38, 30, alpha))
            painter.drawEllipse(circle.adjusted(-spread, -spread + i * 0.6, spread, spread + i * 0.6))
        painter.setPen(QPen(QColor(theme.MOSS if self._hover else theme.LINE), 1.0))
        painter.setBrush(QColor("#FFFDF8" if self._hover else theme.SURFACE))
        painter.drawEllipse(circle)

        logo = logo_pixmap(30)
        painter.drawPixmap(19, 18, logo)

        if self._due > 0:
            badge_rect = QRectF(44, 41, 18, 18)
            painter.setPen(QPen(QColor(theme.SURFACE), 1.5))
            painter.setBrush(QColor(theme.MOSS))
            painter.drawEllipse(badge_rect)
            painter.setPen(QColor(theme.CREAM))
            font = QFont(theme.FONT_SANS)
            font.setPixelSize(10)
            font.setBold(True)
            painter.setFont(font)
            text = "9+" if self._due > 9 else str(self._due)
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint()
            self._window_origin = self.pos()
            self._moved = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin and event.buttons() & Qt.MouseButton.LeftButton:
            current = event.globalPosition().toPoint()
            delta = current - self._drag_origin
            if abs(delta.x()) > 4 or abs(delta.y()) > 4:
                self._moved = True
            if self._moved and self._window_origin is not None:
                self.move(self._window_origin + delta)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_origin is not None:
            was_moved = self._moved
            self._drag_origin = None
            self._window_origin = None
            if was_moved:
                self.move_to(self.x(), self.y())
                self.moved.emit(self.x(), self.y())
            else:
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.open_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        translate = menu.addAction(icon("sparkle", theme.INK_SOFT, 16), "翻译选中文字")
        polish = menu.addAction(icon("wand", theme.INK_SOFT, 16), "润色选中文字")
        ocr = menu.addAction(icon("scan", theme.INK_SOFT, 16), "截图 OCR")
        rain_review = menu.addAction(icon("layers", theme.INK_SOFT, 16), "落词悬浮复习")
        rain_review.setEnabled(self._due > 0)
        ui_review = menu.addAction(icon("cards", theme.INK_SOFT, 16), "界面卡片复习")
        ui_review.setEnabled(self._due > 0)
        stop_rain = None
        if self._rain_active:
            stop_rain = menu.addAction(icon("close", theme.INK_SOFT, 16), "收起桌面落词")
        menu.addSeparator()
        pause_action = menu.addAction("暂停全局快捷键")
        pause_action.setCheckable(True)
        pause_action.setChecked(self._hotkeys_paused)
        open_action = menu.addAction(icon("home", theme.INK_SOFT, 16), "打开拾词")
        hide_action = menu.addAction(icon("close", theme.INK_SOFT, 16), "隐藏悬浮球")
        chosen = menu.exec(event.globalPos())
        if chosen == translate:
            self.translate_requested.emit()
        elif chosen == polish:
            self.polish_requested.emit()
        elif chosen == ocr:
            self.ocr_requested.emit()
        elif chosen == rain_review:
            self.review_requested.emit()
        elif chosen == ui_review:
            self.ui_review_requested.emit()
        elif stop_rain is not None and chosen == stop_rain:
            self.stop_rain_requested.emit()
        elif chosen == pause_action:
            self._hotkeys_paused = bool(pause_action.isChecked())
            self.pause_hotkeys_toggled.emit(self._hotkeys_paused)
        elif chosen == open_action:
            self.open_requested.emit()
        elif chosen == hide_action:
            self.hide_requested.emit()
