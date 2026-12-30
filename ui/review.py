"""The review page: in-UI card recall session and desktop floating-word launcher."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from core.database import Database
from ui import theme
from ui.animation import Motion, fade_in_widget
from ui.icons import icon_pixmap
from ui.particles import burst, dissolve_widget
from ui.popup_format import has_pos, parse_word_senses, render_senses_html
from ui.widgets import (
    Card,
    FadeStackedWidget,
    Hairline,
    PageHeader,
    Sparkline,
    apply_text_density,
    icon_button,
    make_button,
)


def _preview_items(entries: list[dict[str, Any]], limit: int = 4, max_chars: int = 18) -> str:
    """Format short due-entry previews without cutting awkwardly mid-word."""
    parts: list[str] = []
    for entry in entries[:limit]:
        raw = " ".join(str(entry.get("text") or "").split())
        if not raw:
            continue
        if len(raw) <= max_chars:
            parts.append(raw)
        else:
            cut = raw.rfind(" ", 0, max_chars)
            snippet = raw[:cut].rstrip(" ,;:") if cut >= 3 else raw[: max_chars - 1].rstrip()
            parts.append(snippet + "…")
    return "、".join(parts)


class ReviewPage(QWidget):
    changed = Signal()
    translate_requested = Signal()
    speak_requested = Signal(str, str)
    ui_review_started = Signal()
    rain_requested = Signal()
    rain_stop_requested = Signal()
    # Backward-compatible alias kept for callers expecting start_requested
    start_requested = rain_requested

    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self._queue: list[dict[str, Any]] = []
        self._index = 0
        self._session_total = 0
        self._session_done = 0
        self._session_ratings = {"know": 0, "fuzzy": 0, "forgot": 0}
        self._rain_active = False
        self._rain_count = 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 26)
        root.setSpacing(16)
        self.header = PageHeader("REVIEW", "温故", "不是重新背一遍，而是让记忆在快忘记时被找回。")
        root.addWidget(self.header)

        body = QHBoxLayout()
        body.setSpacing(16)
        session_card = Card(padding=0, spacing=0)
        self.stack = FadeStackedWidget(backdrop=theme.SURFACE, radius=float(theme.RADIUS_L))

        # idle (mode chooser)
        idle = QWidget()
        idle_layout = QVBoxLayout(idle)
        idle_layout.setContentsMargins(30, 28, 30, 26)
        idle_layout.setSpacing(7)
        idle_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.idle_icon = QLabel()
        self.idle_icon.setPixmap(icon_pixmap("layers", theme.MOSS, 44, 1.4))
        self.idle_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_layout.addWidget(self.idle_icon)
        self.idle_title = QLabel("准备好开始了吗")
        self.idle_title.setObjectName("SectionTitle")
        self.idle_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_layout.addWidget(self.idle_title)
        self.idle_text = QLabel("可以选择在界面内专注翻卡，或让词块飘落到桌面随手温故。")
        self.idle_text.setObjectName("Muted")
        self.idle_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.idle_text.setWordWrap(True)
        idle_layout.addWidget(self.idle_text)
        self.idle_preview = QLabel("")
        self.idle_preview.setObjectName("Faint")
        self.idle_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.idle_preview.setWordWrap(True)
        idle_layout.addWidget(self.idle_preview)
        idle_layout.addSpacing(10)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        mode_row.addStretch(1)
        self.ui_review_button = make_button("界面卡片复习", "primary", icon_name="cards")
        self.ui_review_button.setToolTip("在当前页面内逐个翻卡记忆，支持 Space 翻面、1/2/3 评分")
        self.ui_review_button.clicked.connect(self.start)
        mode_row.addWidget(self.ui_review_button)

        self.rain_review_button = make_button("落词悬浮复习", "ghost", icon_name="layers")
        self.rain_review_button.setToolTip("在桌面上飘落词块，阅读间隙随时点击查看释义")
        self.rain_review_button.clicked.connect(self.rain_requested)
        self.start_button = self.rain_review_button
        mode_row.addWidget(self.rain_review_button)
        mode_row.addStretch(1)
        idle_layout.addLayout(mode_row)

        self.stop_rain_button = make_button("收起桌面落词", "ghost", icon_name="close")
        self.stop_rain_button.setVisible(False)
        self.stop_rain_button.clicked.connect(self.rain_stop_requested)
        idle_layout.addSpacing(4)
        idle_layout.addWidget(self.stop_rain_button, 0, Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(idle)

        # active (in-UI card review)
        self.active_page = QWidget()
        active_layout = QVBoxLayout(self.active_page)
        active_layout.setContentsMargins(30, 22, 30, 24)
        active_layout.setSpacing(9)
        progress_row = QHBoxLayout()
        progress_row.setSpacing(8)
        self.counter_label = QLabel("1 / 5")
        self.counter_label.setObjectName("Muted")
        progress_row.addWidget(self.counter_label)
        self.session_label = QLabel("界面卡片温故")
        self.session_label.setObjectName("Faint")
        progress_row.addWidget(self.session_label)
        progress_row.addStretch(1)
        self.speak_button = icon_button("speaker", "朗读原文", size=16)
        self.speak_button.clicked.connect(self._speak_current)
        progress_row.addWidget(self.speak_button)
        self.exit_button = make_button("退出", "ghost", icon_name="arrow-left")
        self.exit_button.clicked.connect(self.exit_session)
        progress_row.addWidget(self.exit_button)
        active_layout.addLayout(progress_row)

        self.progress = QProgressBar()
        self.progress.setObjectName("PageReviewProgress")
        self.progress.setTextVisible(False)
        active_layout.addWidget(self.progress)
        active_layout.addSpacing(8)
        self.word_label = QLabel()
        self.word_label.setObjectName("ReviewWord")
        self.word_label.setWordWrap(True)
        self.word_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        active_layout.addWidget(self.word_label)
        self.phonetic_label = QLabel()
        self.phonetic_label.setObjectName("Phonetic")
        active_layout.addWidget(self.phonetic_label)
        self.context_label = QLabel()
        self.context_label.setObjectName("PopupContext")
        self.context_label.setWordWrap(True)
        active_layout.addWidget(self.context_label)
        active_layout.addSpacing(theme.SPACE_L)
        active_layout.addWidget(Hairline())
        active_layout.addSpacing(theme.SPACE_M)

        self.question_box = QWidget()
        question_layout = QVBoxLayout(self.question_box)
        question_layout.setContentsMargins(0, 0, 0, 0)
        question_layout.setSpacing(8)
        hint = QLabel("先别急着翻面，在脑海里过一遍它的意思。")
        hint.setObjectName("ReviewHint")
        question_layout.addWidget(hint)
        reveal = make_button("显示释义  Space", "primary", icon_name="eye")
        reveal.clicked.connect(self.reveal)
        question_layout.addWidget(reveal, 0, Qt.AlignmentFlag.AlignLeft)
        active_layout.addWidget(self.question_box)

        self.answer_box = QWidget()
        answer_layout = QVBoxLayout(self.answer_box)
        answer_layout.setContentsMargins(0, 0, 0, 0)
        answer_layout.setSpacing(10)
        self.translation_label = QLabel()
        self.translation_label.setObjectName("ReviewTranslation")
        self.translation_label.setWordWrap(True)
        self.translation_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        answer_layout.addWidget(self.translation_label)
        self.answer_meta = QLabel("")
        self.answer_meta.setObjectName("Faint")
        answer_layout.addWidget(self.answer_meta)
        rating_row = QHBoxLayout()
        rating_row.setSpacing(8)
        self.forgot_button = make_button("忘了  1", "danger")
        self.forgot_button.clicked.connect(lambda _checked=False: self._rate("forgot"))
        self.fuzzy_button = make_button("模糊  2", "ghost")
        self.fuzzy_button.clicked.connect(lambda _checked=False: self._rate("fuzzy"))
        self.know_button = make_button("认识  3", "primary")
        self.know_button.clicked.connect(lambda _checked=False: self._rate("know"))
        for button in (self.forgot_button, self.fuzzy_button, self.know_button):
            button.setMinimumHeight(38)
            rating_row.addWidget(button, 1)
        answer_layout.addLayout(rating_row)
        self.answer_box.setVisible(False)
        active_layout.addWidget(self.answer_box)
        active_layout.addStretch(1)
        self.stack.addWidget(self.active_page)

        # done
        done = QWidget()
        done_layout = QVBoxLayout(done)
        done_layout.setContentsMargins(30, 28, 30, 26)
        done_layout.setSpacing(8)
        done_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        done_icon = QLabel()
        done_icon.setPixmap(icon_pixmap("check", theme.MOSS, 52, 1.6))
        done_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        done_layout.addWidget(done_icon)
        done_title = QLabel("这一组温故完成了")
        done_title.setObjectName("SectionTitle")
        done_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        done_layout.addWidget(done_title)
        self.done_text = QLabel("")
        self.done_text.setObjectName("Muted")
        self.done_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_text.setWordWrap(True)
        done_layout.addWidget(self.done_text)
        done_layout.addSpacing(8)
        done_actions = QHBoxLayout()
        done_actions.setSpacing(10)
        done_actions.addStretch(1)
        self.again_button = make_button("再来一组", "primary", icon_name="play")
        self.again_button.clicked.connect(self.start)
        done_actions.addWidget(self.again_button)
        self.back_button = make_button("返回温故页", "ghost")
        self.back_button.clicked.connect(self.reset_to_idle)
        done_actions.addWidget(self.back_button)
        done_actions.addStretch(1)
        done_layout.addLayout(done_actions)
        self.stack.addWidget(done)

        session_card.body.addWidget(self.stack, 1)
        body.addWidget(session_card, 5)

        side = QVBoxLayout()
        side.setSpacing(16)
        overview_card = Card(padding=18, spacing=10)
        overview_title = QLabel("记忆概览")
        overview_title.setObjectName("SectionTitle")
        overview_card.body.addWidget(overview_title)
        self.overview_values: dict[str, QLabel] = {}
        for key, label in (
            ("total_reviews", "累计复习"),
            ("today_reviews", "今天复习"),
            ("due", "当前待温故"),
            ("total", "词库总量"),
        ):
            row = QHBoxLayout()
            name = QLabel(label)
            name.setObjectName("Muted")
            row.addWidget(name)
            row.addStretch(1)
            value = QLabel("0")
            value.setObjectName("StatInlineValue")
            row.addWidget(value)
            overview_card.body.addLayout(row)
            self.overview_values[key] = value
        side.addWidget(overview_card)

        rhythm_card = Card(padding=18, spacing=6)
        rhythm_title = QLabel("近七天节奏")
        rhythm_title.setObjectName("SectionTitle")
        rhythm_card.body.addWidget(rhythm_title)
        self.sparkline = Sparkline()
        rhythm_card.body.addWidget(self.sparkline)
        side.addWidget(rhythm_card, 1)

        tip_card = Card(padding=16, spacing=6)
        tip_title = QLabel("快捷键与落词")
        tip_title.setObjectName("SectionTitle")
        tip_card.body.addWidget(tip_title)
        tip_text = QLabel("Space 翻面 · 1 忘了 / 2 模糊 / 3 认识 · Esc 退出；桌面落词可按间隔轻轻浮现。")
        tip_text.setObjectName("Muted")
        tip_text.setWordWrap(True)
        tip_card.body.addWidget(tip_text)
        side.addWidget(tip_card)
        body.addLayout(side, 3)
        root.addLayout(body, 1)

    def set_rain_active(self, active: bool, count: int = 0) -> None:
        self._rain_active = bool(active)
        self._rain_count = max(0, int(count))
        self.stop_rain_button.setVisible(self._rain_active)
        if self._rain_active:
            self.stop_rain_button.setText(f"收起桌面落词（{self._rain_count}）")
            self.rain_review_button.setText("置顶桌面落词")
        else:
            self.rain_review_button.setText("落词悬浮复习")

    def reset_to_idle(self) -> None:
        self._queue = []
        self._index = 0
        self._session_total = 0
        self._session_done = 0
        self.stack.fade_to(0)
        self.refresh()

    def exit_session(self) -> None:
        self.reset_to_idle()

    def refresh(self) -> None:
        stats = self.db.stats()
        for key, label in self.overview_values.items():
            label.setText(str(stats.get(key, 0)))
        self.sparkline.set_points(self.db.review_activity(7))
        due_count = int(stats.get("due", 0))
        if hasattr(self, "again_button"):
            self.again_button.setEnabled(due_count > 0)
        if self.stack.currentIndex() in (1, 2):
            return
        due = self.db.due_entries(limit=10)
        self._session_done = 0
        self._session_total = 0
        self.stack.setCurrentIndex(0)
        if due_count > 0 and due:
            batch = max(1, min(50, self.db.get_int("review_batch_size", 5)))
            self.idle_title.setText(f"{due_count} 个词，正等你重逢")
            if due_count > batch:
                self.idle_text.setText(f"每组 {batch} 个（共 {due_count} 个待温故），可页内翻卡或桌面落词。")
            else:
                self.idle_text.setText("在页面内专注翻卡，或让词块落到桌面上随手点开。")
            preview = _preview_items(due, limit=4, max_chars=18)
            if due_count > 4:
                preview += "…"
            self.idle_preview.setText(preview)
            self.ui_review_button.setEnabled(True)
            self.ui_review_button.setText("界面卡片复习")
            self.rain_review_button.setEnabled(True)
        else:
            self.idle_title.setText("今天没有待温故的词")
            self.idle_text.setText("去读一点新的东西，或者翻译一个刚遇到的生词。")
            self.idle_preview.setText("")
            self.ui_review_button.setEnabled(False)
            self.ui_review_button.setText("词库已清空" if stats["total"] == 0 else "今天已复习完")
            self.rain_review_button.setEnabled(False)

    def start(self) -> None:
        batch = max(1, min(50, self.db.get_int("review_batch_size", 5)))
        self._queue = self.db.due_entries(limit=batch)
        if not self._queue:
            self.stack.setCurrentIndex(0)
            self.refresh()
            return
        self._index = 0
        self._session_total = len(self._queue)
        self._session_done = 0
        self._session_ratings = {"know": 0, "fuzzy": 0, "forgot": 0}
        self.ui_review_started.emit()
        self.stack.fade_to(1)
        self._show_current()
        self.setFocus()

    def _show_current(self) -> None:
        if self._index >= len(self._queue):
            self._finish()
            return
        entry = self._queue[self._index]
        self.counter_label.setText(f"{self._index + 1} / {self._session_total}")
        self.progress.setRange(0, self._session_total)
        self.progress.setValue(min(self._session_total, self._index + 1))
        word_text = str(entry.get("text", ""))
        kind_text = str(entry.get("kind") or "")
        self.word_label.setText(word_text)
        apply_text_density(self.word_label, word_text, kind_text)
        phonetic = str(entry.get("phonetic") or "").strip("/ ")
        self.phonetic_label.setText(f"/{phonetic}/" if phonetic else "")
        self.phonetic_label.setVisible(bool(phonetic))
        context = " ".join(str(entry.get("latest_context") or "").split())
        if len(context) > 300:
            context = context[:299] + "…"
        self.context_label.setText(context)
        self.context_label.setVisible(bool(context))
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
        bits = []
        if entry.get("latest_source_app"):
            bits.append(str(entry["latest_source_app"]))
        bits.append(f"遇见 {entry.get('lookup_count', 1)} 次")
        self.answer_meta.setText("  ·  ".join(bits))
        self.question_box.setVisible(True)
        self.answer_box.setVisible(False)
        self.setFocus()

    def _speak_current(self) -> None:
        if self._index >= len(self._queue):
            return
        entry = self._queue[self._index]
        text = str(entry.get("text") or "").strip()
        if text:
            language = "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in text) else "en"
            self.speak_requested.emit(text, language)

    def reveal(self) -> None:
        self.question_box.setVisible(False)
        self.answer_box.setVisible(True)
        fade_in_widget(self.answer_box, duration=130, start=0.18)

    def _rate(self, rating: str) -> None:
        if self._index >= len(self._queue):
            return
        if self.isVisible():
            dissolve_widget(self.active_page, rating, local_parent=self)
        entry = self._queue[self._index]
        self.db.record_review(int(entry["id"]), rating)
        self._session_ratings[rating] = self._session_ratings.get(rating, 0) + 1
        self._index += 1
        self._session_done += 1
        self.changed.emit()
        self._show_current()
        if self.stack.currentIndex() == 1:
            fade_in_widget(self.question_box, duration=Motion.BASE, start=0.0)

    def _finish(self) -> None:
        self.stack.fade_to(2)
        summary = (
            f"认识 {self._session_ratings['know']} · "
            f"模糊 {self._session_ratings['fuzzy']} · "
            f"忘了 {self._session_ratings['forgot']}"
        )
        self.done_text.setText(
            f"这一组 {self._session_done} 个词已按记忆曲线重新排期。\n{summary}"
        )
        self.progress.setValue(self._session_total)
        self._session_total = 0
        self._session_done = 0
        due_left = int(self.db.stats().get("due", 0))
        self.again_button.setEnabled(due_left > 0)
        self.again_button.setText("再来一组" if due_left > 0 else "今日已清空")
        self.refresh()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self.stack.currentIndex() == 1:
            if event.key() == Qt.Key.Key_Escape:
                self.exit_session()
                return
            if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.answer_box.isHidden():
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
