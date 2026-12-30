"""The overview page: a calm snapshot of the notebook and today's review."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core.database import Database
from ui import theme
from ui.icons import icon
from ui.widgets import Card, EmptyState, EntryRow, PageHeader, StatCard, Sparkline, make_button


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()


class DashboardPage(QWidget):
    translate_requested = Signal()
    polish_requested = Signal()
    ocr_requested = Signal()
    review_requested = Signal()
    rain_review_requested = Signal()
    library_requested = Signal()
    entry_requested = Signal(int)

    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 26)
        layout.setSpacing(16)

        header_row = QHBoxLayout()
        header_row.setSpacing(12)
        today = datetime.now().astimezone()
        weekdays = "一二三四五六日"
        kicker = f"今天 · {today.month}月{today.day}日 星期{weekdays[today.weekday()]}"
        self.header = PageHeader(kicker, "今天，读点什么", "把读到的词留下来，过些天再与它重逢。")
        header_row.addWidget(self.header, 1)
        self.ocr_button = make_button("截图 OCR", "soft", icon_name="scan")
        self.ocr_button.setToolTip("框选屏幕上的图片，识别其中的文字（Alt+O）")
        self.ocr_button.clicked.connect(self.ocr_requested)
        header_row.addWidget(self.ocr_button, 0, Qt.AlignmentFlag.AlignBottom)
        self.polish_button = make_button("润色选区", "soft", icon_name="wand")
        self.polish_button.setToolTip("对其他应用中选中的中英文内容进行表达润色（Alt+E）")
        self.polish_button.clicked.connect(self.polish_requested)
        header_row.addWidget(self.polish_button, 0, Qt.AlignmentFlag.AlignBottom)
        self.translate_button = make_button("翻译选中文字", "primary", icon_name="sparkle")
        self.translate_button.clicked.connect(self.translate_requested)
        header_row.addWidget(self.translate_button, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(header_row)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.stat_total = StatCard("已收集词汇", "0", "累计收录")
        self.stat_today = StatCard("今天新收", "0", "新遇见的表达")
        self.stat_due = StatCard("待温故", "0", "等你翻面")
        self.stat_reviews = StatCard("今天复习", "0", "次回想")
        for card in (self.stat_total, self.stat_today, self.stat_due, self.stat_reviews):
            stats_row.addWidget(card, 1)
        layout.addLayout(stats_row)

        body = QHBoxLayout()
        body.setSpacing(16)
        recent_card = Card(padding=18, spacing=8)
        recent_head = QHBoxLayout()
        recent_title = QLabel("最近收录")
        recent_title.setObjectName("SectionTitle")
        recent_head.addWidget(recent_title)
        recent_head.addStretch(1)
        self.all_button = make_button("查看全部", "link")
        self.all_button.clicked.connect(self.library_requested)
        recent_head.addWidget(self.all_button)
        recent_card.body.addLayout(recent_head)
        self.recent_layout = QVBoxLayout()
        self.recent_layout.setSpacing(0)
        recent_card.body.addLayout(self.recent_layout, 1)
        body.addWidget(recent_card, 5)

        side = QVBoxLayout()
        side.setSpacing(16)
        accent_card = QFrame()
        accent_card.setObjectName("AccentCard")
        accent_layout = QVBoxLayout(accent_card)
        accent_layout.setContentsMargins(19, 16, 19, 17)
        accent_layout.setSpacing(4)
        accent_title = QLabel("该温故了")
        accent_title.setObjectName("AccentTitle")
        accent_layout.addWidget(accent_title)
        accent_text = QLabel("让记忆在恰好的时候，再被轻轻唤起。")
        accent_text.setObjectName("AccentText")
        accent_text.setWordWrap(True)
        accent_layout.addWidget(accent_text)
        accent_layout.addSpacing(5)
        due_row = QHBoxLayout()
        due_row.setSpacing(theme.SPACE_S)
        self.due_number = QLabel("0")
        self.due_number.setObjectName("AccentNumber")
        due_row.addWidget(self.due_number, 0, Qt.AlignmentFlag.AlignBottom)
        due_suffix = QLabel("个词等你")
        due_suffix.setObjectName("AccentText")
        due_suffix.setContentsMargins(0, 0, 0, 6)
        due_row.addWidget(due_suffix, 0, Qt.AlignmentFlag.AlignBottom)
        due_row.addStretch(1)
        accent_layout.addLayout(due_row)
        review_actions = QHBoxLayout()
        review_actions.setSpacing(8)
        self.review_button = make_button("界面复习", "cream", icon_name="cards", icon_color=theme.INK)
        self.review_button.clicked.connect(self.review_requested)
        review_actions.addWidget(self.review_button, 1)
        self.rain_button = make_button("落词复习", "creamGhost", icon_name="layers", icon_color=theme.CREAM)
        self.rain_button.clicked.connect(self.rain_review_requested)
        review_actions.addWidget(self.rain_button, 1)
        accent_layout.addLayout(review_actions)
        side.addWidget(accent_card)

        activity_card = Card(padding=17, spacing=6)
        activity_head = QHBoxLayout()
        activity_title = QLabel("近七天")
        activity_title.setObjectName("SectionTitle")
        activity_head.addWidget(activity_title)
        activity_head.addStretch(1)
        activity_hint = QLabel("复习次数")
        activity_hint.setObjectName("Faint")
        activity_head.addWidget(activity_hint)
        activity_card.body.addLayout(activity_head)
        self.sparkline = Sparkline()
        activity_card.body.addWidget(self.sparkline, 1)
        side.addWidget(activity_card, 1)
        body.addLayout(side, 3)
        layout.addLayout(body, 1)

    def refresh(self) -> None:
        stats = self.db.stats()
        self.stat_total.set_value(stats["total"])
        self.stat_today.set_value(stats["today_new"])
        self.stat_due.set_value(stats["due"])
        self.stat_reviews.set_value(stats["today_reviews"])
        self.due_number.setText(str(stats["due"]))
        has_due = stats["due"] > 0
        self.review_button.setEnabled(has_due)
        self.review_button.setText("界面复习" if has_due else "暂无待复习")
        self.rain_button.setEnabled(has_due)
        self.rain_button.setText("落词复习" if has_due else "暂无落词")
        self.sparkline.set_points(self.db.review_activity(7))

        _clear_layout(self.recent_layout)
        entries = self.db.list_entries(limit=5, sort="recent")
        if not entries:
            empty = EmptyState(
                "book",
                "还没有收录任何词",
                "在任意应用里选中文字，按快捷键或点击悬浮球，第一段译文就会留在这里。",
                "翻译第一段文字",
                self.translate_requested.emit,
            )
            empty.setMinimumHeight(270)
            self.recent_layout.addWidget(empty, 1)
            return
        for index, entry in enumerate(entries):
            row = EntryRow(entry)
            row.clicked.connect(self.entry_requested)
            self.recent_layout.addWidget(row)
        self.recent_layout.addStretch(1)
