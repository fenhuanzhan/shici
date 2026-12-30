"""The vocabulary library: search, filter, inspect and edit collected entries."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.database import Database, human_time
from ui import theme
from ui.dialog import ConfirmDialog, InfoDialog
from ui.icons import icon
from ui.popup_format import has_pos, parse_word_senses, render_senses_html
from ui.widgets import (
    Card,
    EmptyState,
    EntryRow,
    FadeStackedWidget,
    Hairline,
    PageHeader,
    Pill,
    StyledComboBox,
    apply_text_density,
    icon_button,
    make_button,
)


class LibraryPage(QWidget):
    changed = Signal()
    translate_requested = Signal()
    speak_requested = Signal(str, str)

    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self._selected_id: int | None = None
        self._entry: dict[str, Any] | None = None
        self._row_widgets: dict[int, EntryRow] = {}
        self._batch_mode = False
        self._batch_ids: set[int] = set()
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(220)
        self._search_timer.timeout.connect(self.refresh)

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 26)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(10)
        self.header = PageHeader("LIBRARY", "我的生词本", "每一个留下的词，都是下一次读懂文献的伏笔。")
        header.addWidget(self.header, 1)
        self.batch_button = make_button("批量", "ghost", icon_name="check")
        self.batch_button.clicked.connect(lambda _checked=False: self._toggle_batch_mode())
        header.addWidget(self.batch_button, 0, Qt.AlignmentFlag.AlignBottom)
        self.export_button = make_button("导出", "ghost", icon_name="export")
        self.export_button.clicked.connect(self._open_export_menu)
        header.addWidget(self.export_button, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setObjectName("SearchInput")
        self.search.setPlaceholderText("搜索单词、释义或笔记…")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(lambda _: self._search_timer.start())
        toolbar.addWidget(self.search, 1)

        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        for index, (label, kind) in enumerate(
            (("全部", "all"), ("单词", "word"), ("短语", "phrase"), ("句子", "sentence"))
        ):
            chip = QPushButton(label)
            chip.setObjectName("FilterChip")
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            self.filter_group.addButton(chip, index)
            toolbar.addWidget(chip)
        self.filter_group.button(0).setChecked(True)
        self.filter_group.idClicked.connect(lambda _: self.refresh())

        self.sort_combo = StyledComboBox()
        self.sort_combo.addItem("最近更新", "recent")
        self.sort_combo.addItem("字母顺序", "alpha")
        self.sort_combo.addItem("遇见次数", "lookups")
        self.sort_combo.currentIndexChanged.connect(lambda _: self.refresh())
        self.sort_combo.setMinimumWidth(118)
        toolbar.addWidget(self.sort_combo)
        root.addLayout(toolbar)

        self.batch_bar = QFrame()
        self.batch_bar.setObjectName("BatchBar")
        self.batch_bar.setVisible(False)
        batch_layout = QHBoxLayout(self.batch_bar)
        batch_layout.setContentsMargins(14, 6, 10, 6)
        batch_layout.setSpacing(8)
        self.batch_count = QLabel("已选 0 项")
        self.batch_count.setObjectName("BatchCount")
        batch_layout.addWidget(self.batch_count)
        batch_layout.addStretch(1)
        self.batch_select_all = make_button("全选", "ghost")
        self.batch_select_all.clicked.connect(self._select_all_visible)
        batch_layout.addWidget(self.batch_select_all)
        self.batch_delete = make_button("删除选中", "danger", icon_name="trash", icon_color=theme.DANGER)
        self.batch_delete.setEnabled(False)
        self.batch_delete.clicked.connect(self._delete_selected)
        batch_layout.addWidget(self.batch_delete)
        root.addWidget(self.batch_bar)

        body = QHBoxLayout()
        body.setSpacing(14)
        list_card = Card(padding=0, spacing=0)
        list_head = QHBoxLayout()
        list_head.setContentsMargins(16, 12, 16, 8)
        self.count_label = QLabel("0 个词条")
        self.count_label.setObjectName("Muted")
        list_head.addWidget(self.count_label)
        list_head.addStretch(1)
        self.sort_hint = QLabel("按最近更新")
        self.sort_hint.setObjectName("Faint")
        list_head.addWidget(self.sort_hint)
        list_card.body.addLayout(list_head)
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(4, 0, 4, 8)
        self.list_layout.setSpacing(0)
        self.list_scroll.setWidget(self.list_widget)
        list_card.body.addWidget(self.list_scroll, 1)
        body.addWidget(list_card, 5)

        detail_card = Card(padding=0, spacing=0)
        self.detail_stack = FadeStackedWidget(backdrop=theme.SURFACE, radius=float(theme.RADIUS_L))
        empty = EmptyState(
            "search",
            "从左侧选一个词",
            "查看释义、原文语境和遇见次数，也可以补充自己的记忆线索。",
        )
        self.detail_stack.addWidget(empty)
        self.detail_page = QWidget()
        detail_layout = QVBoxLayout(self.detail_page)
        detail_layout.setContentsMargins(18, 16, 18, 14)
        detail_layout.setSpacing(9)
        self.detail_scroll = QScrollArea()
        self.detail_scroll.setWidgetResizable(True)
        self.detail_content = QWidget()
        self.detail_content_layout = QVBoxLayout(self.detail_content)
        self.detail_content_layout.setContentsMargins(0, 0, 4, 0)
        self.detail_content_layout.setSpacing(8)

        top_row = QHBoxLayout()
        self.word_label = QLabel()
        self.word_label.setObjectName("ReviewWord")
        self.word_label.setWordWrap(True)
        self.word_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        top_row.addWidget(self.word_label, 1)
        self.kind_pill = Pill("单词")
        top_row.addWidget(self.kind_pill, 0, Qt.AlignmentFlag.AlignTop)
        self.detail_content_layout.addLayout(top_row)

        self.phonetic_label = QLabel()
        self.phonetic_label.setObjectName("Phonetic")
        self.detail_content_layout.addWidget(self.phonetic_label)

        self.translation_label = QLabel()
        self.translation_label.setObjectName("PopupTranslation")
        self.translation_label.setWordWrap(True)
        self.translation_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail_content_layout.addWidget(self.translation_label)

        self.notes_caption = QLabel("我的笔记")
        self.notes_caption.setObjectName("SectionKicker")
        self.detail_content_layout.addSpacing(theme.SPACE_S)
        self.detail_content_layout.addWidget(self.notes_caption)
        self.notes_label = QLabel()
        self.notes_label.setObjectName("Muted")
        self.notes_label.setWordWrap(True)
        self.notes_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail_content_layout.addWidget(self.notes_label)

        context_caption = QLabel("原文语境")
        context_caption.setObjectName("SectionKicker")
        self.detail_content_layout.addSpacing(theme.SPACE_S)
        self.detail_content_layout.addWidget(context_caption)
        self.context_frame = QFrame()
        self.context_frame.setObjectName("ContextBox")
        ctx_frame_layout = QVBoxLayout(self.context_frame)
        ctx_frame_layout.setContentsMargins(10, 8, 10, 8)
        self.context_box = QLabel()
        self.context_box.setObjectName("PopupContext")
        self.context_box.setWordWrap(True)
        self.context_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ctx_frame_layout.addWidget(self.context_box)
        self.detail_content_layout.addWidget(self.context_frame)

        self.detail_content_layout.addSpacing(theme.SPACE_XS)
        self.meta_label = QLabel()
        self.meta_label.setObjectName("Faint")
        self.meta_label.setWordWrap(True)
        self.detail_content_layout.addWidget(self.meta_label)
        self.detail_content_layout.addStretch(1)

        self.detail_scroll.setWidget(self.detail_content)
        detail_layout.addWidget(self.detail_scroll, 1)

        self.edit_box = QWidget()
        edit_layout = QVBoxLayout(self.edit_box)
        edit_layout.setContentsMargins(0, 0, 0, 0)
        edit_layout.setSpacing(6)
        translation_caption = QLabel("释义")
        translation_caption.setObjectName("PopupKicker")
        edit_layout.addWidget(translation_caption)
        self.edit_translation = QTextEdit()
        self.edit_translation.setFixedHeight(86)
        edit_layout.addWidget(self.edit_translation)
        notes_caption_edit = QLabel("笔记")
        notes_caption_edit.setObjectName("PopupKicker")
        edit_layout.addWidget(notes_caption_edit)
        self.edit_notes = QTextEdit()
        self.edit_notes.setFixedHeight(72)
        edit_layout.addWidget(self.edit_notes)
        edit_buttons = QHBoxLayout()
        edit_buttons.addStretch(1)
        cancel = make_button("取消", "ghost")
        cancel.clicked.connect(self._cancel_edit)
        save = make_button("保存", "primary")
        save.clicked.connect(self._save_edit)
        edit_buttons.addWidget(cancel)
        edit_buttons.addWidget(save)
        edit_layout.addLayout(edit_buttons)
        self.edit_box.setVisible(False)
        detail_layout.addWidget(self.edit_box)

        detail_layout.addWidget(Hairline())
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.speak_button = make_button("朗读", "soft", icon_name="speaker")
        self.speak_button.clicked.connect(self._speak)
        actions.addWidget(self.speak_button)
        self.copy_button = make_button("复制", "soft", icon_name="copy")
        self.copy_button.clicked.connect(self._copy)
        actions.addWidget(self.copy_button)
        actions.addStretch(1)
        self.edit_button = make_button("编辑", "ghost", icon_name="edit")
        self.edit_button.clicked.connect(self._begin_edit)
        actions.addWidget(self.edit_button)
        actions.addSpacing(theme.SPACE_S)
        self.delete_button = make_button("删除", "danger", icon_name="trash", icon_color=theme.DANGER)
        self.delete_button.clicked.connect(self._delete)
        actions.addWidget(self.delete_button)
        detail_layout.addLayout(actions)

        self.detail_stack.addWidget(self.detail_page)

        self.batch_summary_page = QWidget()
        summary_layout = QVBoxLayout(self.batch_summary_page)
        summary_layout.setContentsMargins(24, 28, 24, 24)
        summary_layout.setSpacing(12)
        summary_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.batch_summary_title = QLabel("批量选择模式")
        self.batch_summary_title.setObjectName("SectionTitle")
        self.batch_summary_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        summary_layout.addWidget(self.batch_summary_title)

        self.batch_summary_body = QLabel("在左侧勾选要批量处理的词条")
        self.batch_summary_body.setObjectName("Muted")
        self.batch_summary_body.setWordWrap(True)
        self.batch_summary_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.batch_summary_body.setMaximumWidth(340)
        summary_layout.addWidget(self.batch_summary_body)

        summary_actions = QHBoxLayout()
        summary_actions.setSpacing(8)
        summary_actions.addStretch(1)
        self.batch_summary_delete = make_button(
            "删除选中", "danger", icon_name="trash", icon_color=theme.DANGER
        )
        self.batch_summary_delete.setEnabled(False)
        self.batch_summary_delete.clicked.connect(self._delete_selected)
        summary_actions.addWidget(self.batch_summary_delete)
        self.batch_summary_cancel = make_button("取消批量", "ghost")
        self.batch_summary_cancel.clicked.connect(lambda _c=False: self._toggle_batch_mode(False))
        summary_actions.addWidget(self.batch_summary_cancel)
        summary_actions.addStretch(1)
        summary_layout.addSpacing(6)
        summary_layout.addLayout(summary_actions)

        self.detail_stack.addWidget(self.batch_summary_page)
        self.detail_stack.setCurrentIndex(0)
        detail_card.body.addWidget(self.detail_stack, 1)
        body.addWidget(detail_card, 4)
        root.addLayout(body, 1)

    # ------------------------------------------------------------------ list
    def refresh(self) -> None:
        kind = "all"
        checked = self.filter_group.checkedId()
        if checked == 1:
            kind = "word"
        elif checked == 2:
            kind = "phrase"
        elif checked == 3:
            kind = "sentence"
        sort = str(self.sort_combo.currentData() or "recent")
        entries = self.db.list_entries(self.search.text(), kind, limit=500, sort=sort)
        now_iso = datetime.now(timezone.utc).isoformat()
        due_count = 0
        for item in entries:
            due_at = str(item.get("due_at") or "").strip()
            if due_at and due_at <= now_iso:
                due_count += 1
        self.count_label.setText(
            f"{len(entries)} 个词条 · {due_count} 待温故" if due_count else f"{len(entries)} 个词条"
        )
        self.sort_hint.setText(
            {"recent": "按最近更新", "alpha": "按字母顺序", "lookups": "按遇见次数"}.get(sort, "按最近更新")
        )

        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._row_widgets.clear()

        if not entries:
            empty = EmptyState(
                "search" if self.search.text() else "book",
                "没有找到匹配的词" if self.search.text() else "生词本还是空的",
                "换个关键词试试，或先去阅读里选中一段文字。" if self.search.text() else "去阅读中划选一个词，按快捷键就能把它留在这里。",
                "翻译一段文字" if not self.search.text() else "清空搜索",
                (lambda: self.translate_requested.emit()) if not self.search.text() else self.search.clear,
            )
            empty.setMinimumHeight(300)
            self.list_layout.addWidget(empty, 1)
            if self._batch_mode:
                self._batch_mode = False
                self.batch_bar.setVisible(False)
                self.batch_button.setText("批量")
                self.edit_button.setEnabled(True)
                self.delete_button.setEnabled(True)
            self._batch_ids.clear()
            self._update_batch_bar()
            self._show_empty_detail()
            return

        visible_ids = {int(entry["id"]) for entry in entries}
        self._batch_ids &= visible_ids
        selected_present = False
        for entry in entries:
            entry_id = int(entry["id"])
            row = EntryRow(entry)
            row.clicked.connect(self._select_entry)
            row.checked_changed.connect(self._on_batch_checked)
            row.set_batch_mode(self._batch_mode)
            row.set_checked(entry_id in self._batch_ids)
            if entry_id == self._selected_id:
                row.set_selected(True)
                selected_present = True
            self._row_widgets[entry_id] = row
            self.list_layout.addWidget(row)
        self.list_layout.addStretch(1)
        self._update_batch_bar()

        if self._batch_mode:
            batch_idx = self.detail_stack.indexOf(self.batch_summary_page)
            if self.detail_stack.currentIndex() != batch_idx:
                self.detail_stack.setCurrentIndex(batch_idx)
        elif not selected_present:
            self._select_entry(int(entries[0]["id"]))
        elif self._entry and int(self._entry.get("id", 0)) == self._selected_id:
            self._load_detail(self._selected_id)

    def _toggle_batch_mode(self, enabled: bool | None = None) -> None:
        self._batch_mode = not self._batch_mode if enabled is None else bool(enabled)
        if not self._batch_mode:
            self._batch_ids.clear()
        self.batch_bar.setVisible(self._batch_mode)
        self.batch_button.setText("取消批量" if self._batch_mode else "批量")
        self.edit_button.setEnabled(not self._batch_mode)
        self.delete_button.setEnabled(not self._batch_mode)
        for entry_id, row in self._row_widgets.items():
            row.set_batch_mode(self._batch_mode)
            row.set_checked(entry_id in self._batch_ids)
        self._update_batch_bar()
        if self._batch_mode:
            batch_idx = self.detail_stack.indexOf(self.batch_summary_page)
            if self.detail_stack.currentIndex() != batch_idx:
                self.detail_stack.fade_to(batch_idx)
        else:
            if self._selected_id and self._selected_id in self._row_widgets:
                self._load_detail(self._selected_id)
            elif self._row_widgets:
                self._select_entry(next(iter(self._row_widgets)))
            else:
                self._show_empty_detail()

    def _on_batch_checked(self, entry_id: int, checked: bool) -> None:
        if checked:
            self._batch_ids.add(int(entry_id))
        else:
            self._batch_ids.discard(int(entry_id))
        self._update_batch_bar()

    def _update_batch_bar(self) -> None:
        if not hasattr(self, "batch_count"):
            return
        count = len(self._batch_ids)
        self.batch_count.setText(f"已选 {count} 项")
        self.batch_delete.setEnabled(count > 0)
        visible_ids = set(self._row_widgets)
        all_selected = bool(visible_ids) and visible_ids <= self._batch_ids
        self.batch_select_all.setText("取消全选" if all_selected else "全选")
        if hasattr(self, "batch_summary_delete"):
            self.batch_summary_delete.setEnabled(count > 0)
            if count == 0:
                self.batch_summary_title.setText("批量选择模式")
                self.batch_summary_body.setText("在左侧勾选要批量处理的词条")
            else:
                self.batch_summary_title.setText(f"已选中 {count} 个词条")
                selected_names = [
                    str(row.entry.get("text") or "").strip()
                    for eid, row in self._row_widgets.items()
                    if eid in self._batch_ids
                ]
                preview = [f"「{name}」" for name in selected_names[:8] if name]
                if count > 8:
                    text = "、".join(preview) + f"\n等 {count} 个词条"
                elif preview:
                    text = "、".join(preview)
                else:
                    text = f"共选中 {count} 个词条"
                self.batch_summary_body.setText(text)

    def _select_all_visible(self) -> None:
        visible_ids = set(self._row_widgets)
        if not visible_ids:
            return
        if visible_ids <= self._batch_ids:
            for entry_id in visible_ids:
                row = self._row_widgets.get(entry_id)
                if row:
                    row.set_checked(False)
            self._batch_ids -= visible_ids
        else:
            for entry_id in visible_ids:
                row = self._row_widgets.get(entry_id)
                if row:
                    row.set_checked(True)
            self._batch_ids |= visible_ids
        self._update_batch_bar()

    def _delete_selected(self) -> None:
        if not self._batch_ids:
            return
        target_ids = [
            eid for eid in self._row_widgets if eid in self._batch_ids
        ] + sorted(self._batch_ids - set(self._row_widgets))
        count = len(target_ids)
        names: list[str] = []
        for eid in target_ids:
            row = self._row_widgets.get(eid)
            if row is not None:
                name = str(row.entry.get("text") or "").strip()
            else:
                entry = self.db.get_entry(eid)
                name = str(entry.get("text") or "").strip() if entry else ""
            if name:
                names.append(name)
        preview = "、".join(f"「{n}」" for n in names[:5])
        if count > 5 and preview:
            detail_line = f"{preview} 等 {count} 个词条"
        elif preview:
            detail_line = preview
        else:
            detail_line = f"选中的 {count} 个词条"
        answer = ConfirmDialog.ask(
            self,
            "删除选中的词条",
            f"确定要从生词本中删除 {detail_line} 吗？\n这次操作无法撤销。",
            confirm_text="删除",
            cancel_text="保留",
            danger=True,
        )
        if not answer:
            return
        self.db.delete_entries(target_ids)
        self._batch_ids.clear()
        self._batch_mode = False
        self.batch_bar.setVisible(False)
        self.batch_button.setText("批量")
        self.edit_button.setEnabled(True)
        self.delete_button.setEnabled(True)
        self._selected_id = None
        self._entry = None
        self.refresh()
        self.changed.emit()

    def _select_entry(self, entry_id: int) -> None:
        self._selected_id = int(entry_id)
        for row_id, row in self._row_widgets.items():
            row.set_selected(row_id == self._selected_id)
        self._load_detail(self._selected_id)

    def _show_empty_detail(self) -> None:
        self._entry = None
        self.detail_stack.setCurrentIndex(0)

    def _load_detail(self, entry_id: int | None) -> None:
        if not entry_id:
            self._show_empty_detail()
            return
        entry = self.db.get_entry(entry_id)
        if entry is None:
            self._selected_id = None
            self._show_empty_detail()
            return
        self._entry = entry
        detail_idx = self.detail_stack.indexOf(self.detail_page)
        if self.detail_stack.currentIndex() != detail_idx:
            self.detail_stack.fade_to(detail_idx)
        self.edit_box.setVisible(False)
        self.detail_scroll.setVisible(True)
        word_text = str(entry.get("text", ""))
        kind_text = str(entry.get("kind") or "")
        self.word_label.setText(word_text)
        apply_text_density(self.word_label, word_text, kind_text)
        phonetic = str(entry.get("phonetic") or "").strip("/ ")
        self.phonetic_label.setText(f"/{phonetic}/" if phonetic else "")
        self.phonetic_label.setVisible(bool(phonetic))
        self.kind_pill.setText(
            {"word": "单词", "phrase": "短语", "sentence": "句子"}.get(kind_text, "词")
        )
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
        notes = str(entry.get("notes") or "").strip()
        self.notes_label.setText(notes or "还没有笔记。点“编辑”写下让你记住它的线索。")
        self.notes_label.setObjectName("Muted" if notes else "Faint")
        self.notes_label.style().unpolish(self.notes_label)
        self.notes_label.style().polish(self.notes_label)
        context = str(entry.get("latest_context") or "").strip()
        self.context_box.setText(context or "这个词没有记录原文语境。")
        self.context_box.setObjectName("PopupContext" if context else "Faint")
        self.context_box.style().unpolish(self.context_box)
        self.context_box.style().polish(self.context_box)
        self.context_frame.setVisible(True)
        self.context_box.setVisible(True)
        line1_bits = []
        if entry.get("latest_source_app"):
            line1_bits.append(str(entry["latest_source_app"]))
        if entry.get("created_at"):
            line1_bits.append(f"收录于 {human_time(str(entry['created_at']))}")
        line2_bits = [
            f"遇见 {entry.get('lookup_count', 1)} 次",
            f"复习 {entry.get('review_count', 0)} 次",
        ]
        if entry.get("due_at"):
            line2_bits.append(f"下次 {human_time(str(entry['due_at']))}")
        meta_lines = []
        if line1_bits:
            meta_lines.append(" · ".join(line1_bits))
        meta_lines.append(" · ".join(line2_bits))
        self.meta_label.setText("\n".join(meta_lines))

    # ------------------------------------------------------------------ actions
    def _begin_edit(self) -> None:
        if not self._entry:
            return
        self.edit_translation.setPlainText(str(self._entry.get("translation", "")))
        self.edit_notes.setPlainText(str(self._entry.get("notes", "")))
        self.detail_scroll.setVisible(False)
        self.edit_box.setVisible(True)
        self.edit_translation.setFocus()

    def _cancel_edit(self) -> None:
        self.edit_box.setVisible(False)
        self.detail_scroll.setVisible(True)

    def _save_edit(self) -> None:
        if not self._entry:
            return
        entry_id = int(self._entry["id"])
        self.db.update_entry(
            entry_id,
            translation=self.edit_translation.toPlainText(),
            notes=self.edit_notes.toPlainText(),
        )
        self._load_detail(entry_id)
        self.changed.emit()

    def _copy(self) -> None:
        if not self._entry:
            return
        QApplication.clipboard().setText(str(self._entry.get("translation", "")))

    def _speak(self) -> None:
        if not self._entry:
            return
        text = str(self._entry.get("text", ""))
        language = "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in text) else "en"
        self.speak_requested.emit(text, language)

    def _delete(self) -> None:
        if self._batch_mode:
            if self._batch_ids:
                self._delete_selected()
            return
        if not self._entry:
            return
        text = str(self._entry.get("text", ""))
        answer = ConfirmDialog.ask(
            self,
            "删除词条",
            f"确定要从生词本中删除「{text}」吗？\n这次操作无法撤销。",
            confirm_text="删除",
            cancel_text="保留",
            danger=True,
        )
        if not answer:
            return
        self.db.delete_entry(int(self._entry["id"]))
        self._selected_id = None
        self._entry = None
        self.refresh()
        self.changed.emit()

    def _open_export_menu(self) -> None:
        menu = QMenu(self)
        csv_action = menu.addAction("导出为 CSV 表格")
        md_action = menu.addAction("导出为 Markdown 笔记")
        chosen = menu.exec(self.export_button.mapToGlobal(self.export_button.rect().bottomLeft()))
        if chosen == csv_action:
            self._export("csv")
        elif chosen == md_action:
            self._export("markdown")

    def _export(self, kind: str) -> None:
        default = str(Path.home() / ("拾词生词本.csv" if kind == "csv" else "拾词生词本.md"))
        filters = "CSV 文件 (*.csv)" if kind == "csv" else "Markdown 文件 (*.md)"
        path, _ = QFileDialog.getSaveFileName(self, "导出词库", default, filters)
        if not path:
            return
        if kind == "csv":
            if not path.lower().endswith(".csv"):
                path += ".csv"
            count = self.db.export_csv(path)
        else:
            if not path.lower().endswith(".md"):
                path += ".md"
            count = self.db.export_markdown(path)
        InfoDialog.show_message(self, "导出完成", f"已导出 {count} 个词条到：\n{path}")

    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()
