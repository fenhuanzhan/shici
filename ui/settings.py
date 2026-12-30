"""Settings page: translation provider, capture behaviour, review rhythm and data."""

from __future__ import annotations

import os
import subprocess
import weakref
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QAbstractAnimation,
    QPropertyAnimation,
    QThread,
    QTimer,
    QUrl,
    QVariantAnimation,
    Qt,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QDesktopServices, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.autostart import is_autostart_enabled
from core.database import Database, polish_provider_is_explicit
from core.hotkey import (
    COMMON_EXCLUDED_APPS,
    HOTKEY_PRESETS,
    format_hotkey,
    is_conflict_prone_hotkey,
    is_valid_hotkey,
    normalize_hotkey,
    parse_excluded_apps,
    parse_hotkey,
)
from core.offline_dict import OfflineDictionary
from core.paths import APP_NAME, VERSION, app_data_dir
from core.translator import (
    CLOUD_API_FORMATS,
    CLOUD_API_PRESETS,
    POLISH_DOMAIN_PRESETS,
    POLISH_STYLES,
    Translator,
    is_local_endpoint,
)
from ui import theme
from ui.animation import Motion, dur, fade_in_widget, stop_anim
from ui.dialog import ConfirmDialog, InfoDialog
from ui.icons import icon
from ui.widgets import (
    Card,
    FadeStackedWidget,
    Hairline,
    PageHeader,
    SegmentedBar,
    StyledComboBox,
    StyledSpinBox,
    ToggleSwitch,
    icon_button,
    make_button,
)


class HotkeyEdit(QLineEdit):
    capture_started = Signal()
    capture_finished = Signal()
    changed = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setPlaceholderText("未启用（点击录制，Backspace 停用）")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedWidth(210)
        self._capturing = False
        self._before_capture = ""
        self._sequence = ""

    def set_sequence(self, sequence: str) -> None:
        canonical = normalize_hotkey(sequence)
        self._sequence = canonical
        self.setText(format_hotkey(canonical) if canonical else "")

    def sequence(self) -> str:
        raw_text = self.text().strip()
        if raw_text and raw_text not in {"请按下组合键或鼠标键…", "左/右键需搭配 Ctrl/Alt/Shift"}:
            return normalize_hotkey(raw_text) or self._sequence
        return self._sequence

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        if not self._capturing:
            self._capturing = True
            self._before_capture = self.text()
            self.setText("请按下组合键或鼠标键…")
            self.setProperty("capturing", True)
            self.style().unpolish(self)
            self.style().polish(self)
            self.capture_started.emit()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        if self._capturing:
            self._capturing = False
            if self.text() in {"请按下组合键或鼠标键…", "左/右键需搭配 Ctrl/Alt/Shift"}:
                self.setText(self._before_capture)
            self.setProperty("capturing", False)
            self.style().unpolish(self)
            self.style().polish(self)
            self.capture_finished.emit()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self._capturing:
            event.accept()
            return
        super().contextMenuEvent(event)

    @staticmethod
    def _modifier_parts(modifiers: Qt.KeyboardModifier) -> list[str]:
        parts: list[str] = []
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if modifiers & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")
        if modifiers & Qt.KeyboardModifier.MetaModifier:
            parts.append("Win")
        return parts

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._capturing:
            super().mousePressEvent(event)
            return
        btn = event.button()
        button_map = {
            Qt.MouseButton.LeftButton: "MouseLeft",
            Qt.MouseButton.RightButton: "MouseRight",
            Qt.MouseButton.MiddleButton: "MouseMiddle",
            Qt.MouseButton.BackButton: "MouseX1",
            Qt.MouseButton.ForwardButton: "MouseX2",
        }
        mouse_name = button_map.get(btn)
        if not mouse_name:
            event.accept()
            return
        parts = self._modifier_parts(event.modifiers())
        if mouse_name in {"MouseLeft", "MouseRight"} and not parts:
            self.setText("左/右键需搭配 Ctrl/Alt/Shift")
            event.accept()
            return
        canonical = normalize_hotkey("+".join([*parts, mouse_name]))
        self._sequence = canonical
        self.setText(format_hotkey(canonical))
        self.changed.emit(canonical)
        self.clearFocus()
        event.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if not self._capturing:
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_Escape:
            self.clearFocus()
            return
        modifiers = event.modifiers()
        key = event.key()
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and not self._modifier_parts(modifiers):
            self._sequence = ""
            self.setText("")
            self.changed.emit("")
            self.clearFocus()
            return
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Meta,
            Qt.Key.Key_unknown,
        ):
            return
        parts = self._modifier_parts(modifiers)
        is_fn_key = Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24
        if not parts and not is_fn_key:
            return
        if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            parts.append(chr(key).upper())
        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            parts.append(chr(key))
        elif is_fn_key:
            parts.append(f"F{key - Qt.Key.Key_F1 + 1}")
        elif key == Qt.Key.Key_Space:
            parts.append("Space")
        elif key == Qt.Key.Key_Tab:
            parts.append("Tab")
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            parts.append("Enter")
        elif key == Qt.Key.Key_Up:
            parts.append("Up")
        elif key == Qt.Key.Key_Down:
            parts.append("Down")
        elif key == Qt.Key.Key_Left:
            parts.append("Left")
        elif key == Qt.Key.Key_Right:
            parts.append("Right")
        else:
            return
        canonical = normalize_hotkey("+".join(parts))
        self._sequence = canonical
        self.setText(format_hotkey(canonical))
        self.changed.emit(canonical)
        self.clearFocus()


def _describe_test_error(exc: Exception) -> str:
    message = " ".join(str(exc).split()) or exc.__class__.__name__
    detail = getattr(exc, "detail", "")
    if isinstance(detail, str):
        detail = " ".join(detail.split())
    if detail and detail not in message:
        return f"{message}（{detail[:180]}）"
    return message


class _TestThread(QThread):
    finished_result = Signal(bool, str)

    def __init__(
        self,
        translator: Translator,
        mode: str = "translate",
        parent=None,
        *,
        base_url: str = "",
        api_key: str = "",
        model: str = "",
        api_format: str = "openai",
        is_local: bool = False,
        target_label: str = "",
    ):
        super().__init__(parent)
        self.translator = translator
        self.mode = mode
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.api_format = api_format
        self.is_local = is_local
        self.target_label = target_label

    def run(self) -> None:
        try:
            if self.mode == "polish":
                res = self.translator.test_polish(
                    base_url=self.base_url,
                    api_key=self.api_key,
                    model=self.model,
                    api_format=self.api_format,
                    is_local=self.is_local,
                )
                output = res.polished
            else:
                res = self.translator.test_translation(
                    base_url=self.base_url,
                    api_key=self.api_key,
                    model=self.model,
                    api_format=self.api_format,
                    is_local=self.is_local,
                )
                output = res.translation
            prefix = f"{self.target_label} · " if self.target_label else ""
            self.finished_result.emit(True, f"{prefix}{res.provider} · {output[:70]}")
        except Exception as exc:
            self.finished_result.emit(False, _describe_test_error(exc))


class _DetectModelsThread(QThread):
    finished_models = Signal(bool, list, str)

    def __init__(self, translator: Translator, base_url: str, api_key: str, parent=None):
        super().__init__(parent)
        self.translator = translator
        self.base_url = base_url
        self.api_key = api_key

    def run(self) -> None:
        try:
            models = self.translator.list_local_models(self.base_url, self.api_key)
            self.finished_models.emit(True, models, "")
        except Exception as exc:
            self.finished_models.emit(False, [], str(exc))


class _LaunchLocalThread(QThread):
    finished_launch = Signal(bool, list, str)

    def __init__(self, translator: Translator, script_path: str, base_url: str, api_key: str, parent=None):
        super().__init__(parent)
        self.translator = translator
        self.script_path = script_path
        self.base_url = base_url
        self.api_key = api_key

    def run(self) -> None:
        try:
            try:
                existing = self.translator.list_local_models(self.base_url, self.api_key)
                if existing:
                    self.finished_launch.emit(True, existing, "本地服务已在运行")
                    return
            except Exception:
                pass
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                ["cmd.exe", "/c", self.script_path],
                cwd=str(Path(self.script_path).parent),
                capture_output=True,
                text=True,
                timeout=90,
                creationflags=flags,
            )
            models = self.translator.list_local_models(self.base_url, self.api_key)
            if models:
                self.finished_launch.emit(True, models, "本地模型已就绪")
            elif proc.returncode == 0:
                self.finished_launch.emit(True, [], "启动脚本已执行，可点击检测模型")
            else:
                err = (proc.stderr or proc.stdout or "").strip()
                self.finished_launch.emit(False, [], err[:140] or f"脚本退出码 {proc.returncode}")
        except Exception as exc:
            self.finished_launch.emit(False, [], str(exc))


class _BottomFade(QWidget):
    """Soft paper fade at the bottom of a scroll viewport so clipped rows never look harsh."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedHeight(22)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        grad = QLinearGradient(0, 0, 0, self.height())
        c0 = QColor(theme.PAPER)
        c0.setAlpha(0)
        c1 = QColor(theme.PAPER)
        c1.setAlpha(245)
        grad.setColorAt(0.0, c0)
        grad.setColorAt(1.0, c1)
        painter.fillRect(self.rect(), grad)
        painter.end()


class SettingsPage(QWidget):
    saved = Signal(dict)
    hotkey_capture_started = Signal()
    hotkey_capture_finished = Signal()
    data_cleared = Signal()

    def __init__(self, db: Database, parent: QWidget | None = None):
        super().__init__(parent)
        self.db = db
        self._test_thread: _TestThread | None = None
        self._detect_thread: _DetectModelsThread | None = None
        self._launch_thread: _LaunchLocalThread | None = None
        self._loading = False
        self._polish_pin_explicit = False
        self._scroll_anim: QPropertyAnimation | None = None
        self._scroll_programmatic = False
        self._section_cards: list[Card] = []
        self._section_buttons: list[QPushButton] = []
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._clear_save_status)

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 20)
        root.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(PageHeader("SETTINGS", "设置", "调整拾词与你相处的方式。所有数据只保存在这台电脑上。"), 1)
        root.addLayout(header)

        self.section_bar = SegmentedBar(pill_style="cream")
        self._section_group = QButtonGroup(self)
        self._section_group.setExclusive(True)
        for idx, title in enumerate(
            ("翻译源", "模型与润色", "快捷键与取词", "温故与界面", "隐私与数据")
        ):
            btn = QPushButton(title)
            btn.setObjectName("SegmentButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._section_group.addButton(btn)
            self.section_bar.add_button(btn)
            btn.clicked.connect(lambda _c=False, i=idx: self._scroll_to_section(i))
            self._section_buttons.append(btn)
        self._section_buttons[0].setChecked(True)
        section_row = QHBoxLayout()
        section_row.addWidget(self.section_bar)
        section_row.addStretch(1)
        root.addLayout(section_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._scroll = scroll
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 12, 32)
        self.content_layout.setSpacing(14)
        scroll.setWidget(content)
        scroll.verticalScrollBar().valueChanged.connect(self._sync_section_from_scroll)
        root.addWidget(scroll, 1)
        self._scroll_fade = _BottomFade(scroll.viewport())
        self._scroll_fade.raise_()

        # ------------------------------------------------------------ translation
        translation_card = Card(padding=18, spacing=10)
        section = QLabel("翻译源")
        section.setObjectName("SectionTitle")
        translation_card.body.addWidget(section)
        section_hint = QLabel("默认优先查本地离线词典；遇到长句或学术内容可随时切换到本地或云端大模型。")
        section_hint.setObjectName("Muted")
        section_hint.setWordWrap(True)
        translation_card.body.addWidget(section_hint)

        provider_row = QHBoxLayout()
        provider_label = QLabel("当前翻译源")
        provider_label.setObjectName("Muted")
        provider_row.addWidget(provider_label)
        provider_row.addStretch(1)
        self.provider_combo = StyledComboBox()
        self.provider_combo.setFixedWidth(330)
        self.provider_combo.addItem("本地词典优先 · 离线词典 + 免费补充", "mymemory")
        self.provider_combo.addItem("本地大模型 · llama.cpp / Ollama", "local")
        self.provider_combo.addItem("云端大模型 · DeepSeek / Claude 等", "openai")
        self.provider_combo.addItem("DeepL 翻译", "deepl")
        self.provider_combo.currentIndexChanged.connect(self._provider_changed)
        provider_row.addWidget(self.provider_combo)
        translation_card.body.addLayout(provider_row)
        translation_card.body.addWidget(Hairline())

        self.provider_stack = FadeStackedWidget(backdrop=theme.SURFACE, radius=0.0)
        # 0: free / local dictionary page
        free_page = QWidget()
        free_layout = QVBoxLayout(free_page)
        free_layout.setContentsMargins(0, 4, 0, 0)
        free_layout.setSpacing(6)
        free_note = QLabel(
            "英文单词与常用短语优先检索本地离线词典（内置 FreeDict，支持扩充 ECDICT），响应更快；"
            "本地未收录词条与长句再由有道词典 / MyMemory 在线补充，无需密钥。"
        )
        free_note.setObjectName("Muted")
        free_note.setWordWrap(True)
        free_layout.addWidget(free_note)
        email_row = QHBoxLayout()
        email_label = QLabel("联系邮箱")
        email_label.setObjectName("Muted")
        email_row.addWidget(email_label)
        email_row.addStretch(1)
        self.email_edit = QLineEdit()
        self.email_edit.setPlaceholderText("可选，填入后免费额度略高")
        self.email_edit.setFixedWidth(330)
        email_row.addWidget(self.email_edit)
        free_layout.addLayout(email_row)
        self.provider_stack.addWidget(free_page)

        # 1: local LLM link page (full inputs live in the LLM & Polish card below so they stay visible anytime)
        local_ref_page = QWidget()
        local_ref_layout = QVBoxLayout(local_ref_page)
        local_ref_layout.setContentsMargins(0, 4, 0, 0)
        local_ref_note = QLabel(
            "已选择本地大模型作为翻译引擎：请在下方「大模型与表达润色 → 本地大模型」中配置接口地址与模型。"
        )
        local_ref_note.setObjectName("Muted")
        local_ref_note.setWordWrap(True)
        local_ref_layout.addWidget(local_ref_note)
        self.provider_stack.addWidget(local_ref_page)

        # 2: cloud LLM link page
        cloud_ref_page = QWidget()
        cloud_ref_layout = QVBoxLayout(cloud_ref_page)
        cloud_ref_layout.setContentsMargins(0, 4, 0, 0)
        cloud_ref_note = QLabel(
            "已选择云端大模型作为翻译引擎：请在下方「大模型与表达润色 → 云端 API」中选择服务预设、格式并填写 API Key。"
        )
        cloud_ref_note.setObjectName("Muted")
        cloud_ref_note.setWordWrap(True)
        cloud_ref_layout.addWidget(cloud_ref_note)
        self.provider_stack.addWidget(cloud_ref_page)

        # 3: deepl page
        deepl_page = QWidget()
        deepl_layout = QVBoxLayout(deepl_page)
        deepl_layout.setContentsMargins(0, 4, 0, 0)
        deepl_layout.setSpacing(6)
        deepl_row = QHBoxLayout()
        deepl_label = QLabel("API Key")
        deepl_label.setObjectName("Muted")
        deepl_row.addWidget(deepl_label)
        deepl_row.addStretch(1)
        self.deepl_key_edit = self._password_field("DeepL API Key")
        self.deepl_key_edit.setFixedWidth(330)
        deepl_row.addWidget(self.deepl_key_edit)
        deepl_layout.addLayout(deepl_row)
        deepl_note = QLabel("使用 DeepL API Free 端点；账号注册与额度以 DeepL 官网为准。")
        deepl_note.setObjectName("Faint")
        deepl_note.setWordWrap(True)
        deepl_layout.addWidget(deepl_note)
        self.provider_stack.addWidget(deepl_page)
        translation_card.body.addWidget(self.provider_stack)
        translation_card.body.addWidget(Hairline())

        offline_row = self._setting_row(
            "离线词典", "在线词典不可用时自动查本地 FreeDict，断网也有音标与释义。"
        )
        self.offline_switch = ToggleSwitch()
        offline_row.addWidget(self.offline_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        translation_card.body.addLayout(offline_row)

        dict_path_row = QHBoxLayout()
        dict_path_label = QLabel("扩展词典")
        dict_path_label.setObjectName("Muted")
        dict_path_row.addWidget(dict_path_label)
        dict_path_row.addStretch(1)
        self.offline_path_edit = QLineEdit()
        self.offline_path_edit.setPlaceholderText("可选：ECDICT stardict.db")
        self.offline_path_edit.setFixedWidth(210)
        dict_path_row.addWidget(self.offline_path_edit)
        dict_scan = make_button("自动查找", "ghost", icon_name="refresh")
        dict_scan.clicked.connect(self._auto_find_dict)
        dict_path_row.addWidget(dict_scan)
        dict_browse = make_button("选择…", "ghost", icon_name="external")
        dict_browse.clicked.connect(self._choose_dict)
        dict_path_row.addWidget(dict_browse)
        translation_card.body.addLayout(dict_path_row)
        self.dict_status = QLabel("内置 FreeDict 词典")
        self.dict_status.setObjectName("Faint")
        translation_card.body.addWidget(self.dict_status)
        self.content_layout.addWidget(translation_card)

        # ------------------------------------------------------------ LLM & Polish
        llm_card = Card(padding=18, spacing=10)
        llm_title = QLabel("模型与润色")
        llm_title.setObjectName("SectionTitle")
        llm_card.body.addWidget(llm_title)
        llm_hint = QLabel("无论当前翻译源是否设为“本地词典优先”，下方均可直接配置本地大模型或云端 API 接口。")
        llm_hint.setObjectName("Muted")
        llm_hint.setWordWrap(True)
        llm_card.body.addWidget(llm_hint)
        llm_card.body.addWidget(Hairline())

        polish_provider_row = self._setting_row(
            "润色模型来源",
            "自动会跟随翻译源；翻译源为词典等非大模型项时，优先已配置的云端模型，否则使用本地模型。也可在此单独固定来源。",
        )
        self.polish_provider_combo = StyledComboBox()
        self.polish_provider_combo.setFixedWidth(330)
        self.polish_provider_combo.addItem("自动（跟随翻译源；优先已配置云端）", "auto")
        self.polish_provider_combo.addItem("本地大模型（8081 / llama.cpp）", "local")
        self.polish_provider_combo.addItem("云端大模型（使用下方云端 API）", "cloud")
        self.polish_provider_combo.currentIndexChanged.connect(self._polish_provider_changed)
        polish_provider_row.addWidget(self.polish_provider_combo)
        llm_card.body.addLayout(polish_provider_row)

        polish_style_row = self._setting_row(
            "默认润色风格",
            "划词润色时保持原文语言不变，仅优化语法、表达和语气。",
        )
        self.polish_style_combo = StyledComboBox()
        self.polish_style_combo.setFixedWidth(330)
        for style_key, (style_label, *_) in POLISH_STYLES.items():
            self.polish_style_combo.addItem(style_label, style_key)
        polish_style_row.addWidget(self.polish_style_combo)
        llm_card.body.addLayout(polish_style_row)

        self.polish_protect_switch = ToggleSwitch()
        llm_card.body.addLayout(
            self._switch_row(
                "公式与引用保护",
                "润色学术文本时保持 LaTeX（$...$）、\\cite{}、[1]、代码与链接原样不被改写。",
                self.polish_protect_switch,
            )
        )

        preset_row = self._setting_row(
            "领域指令模板",
            "可选学术摘要、审稿回复等常用语气预设，填入下方自定义指令框。",
        )
        self.polish_preset_combo = StyledComboBox()
        self.polish_preset_combo.setFixedWidth(330)
        for p_key, (p_label, _) in POLISH_DOMAIN_PRESETS.items():
            self.polish_preset_combo.addItem(p_label, p_key)
        self.polish_preset_combo.activated.connect(self._polish_domain_selected)
        preset_row.addWidget(self.polish_preset_combo)
        llm_card.body.addLayout(preset_row)

        custom_prompt_row = self._setting_row(
            "自定义润色要求",
            "附加在所有润色风格之上，如“保留美式拼写”或领域术语要求（留空则不附加）。",
        )
        self.polish_custom_edit = QLineEdit()
        self.polish_custom_edit.setPlaceholderText("可选：例如 Use US English and IEEE abstract style")
        self.polish_custom_edit.setFixedWidth(330)
        custom_prompt_row.addWidget(self.polish_custom_edit)
        llm_card.body.addLayout(custom_prompt_row)
        llm_card.body.addWidget(Hairline())

        self.llm_card = llm_card
        llm_tab_row = QHBoxLayout()
        llm_tab_label = QLabel("接口配置")
        llm_tab_label.setObjectName("Muted")
        llm_tab_row.addWidget(llm_tab_label)
        llm_tab_row.addStretch(1)
        self._llm_tab_group = QButtonGroup(self)
        self._llm_tab_group.setExclusive(True)
        self.llm_tab_bar = SegmentedBar(pill_style="ink")
        self.llm_local_tab = QPushButton("本地大模型 (8081)")
        self.llm_local_tab.setObjectName("SegmentButtonInk")
        self.llm_local_tab.setCheckable(True)
        self.llm_local_tab.setMinimumWidth(148)
        self.llm_local_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.llm_local_tab.clicked.connect(lambda _c=False: self._switch_llm_tab(0))
        self.llm_cloud_tab = QPushButton("云端大模型 API")
        self.llm_cloud_tab.setObjectName("SegmentButtonInk")
        self.llm_cloud_tab.setCheckable(True)
        self.llm_cloud_tab.setMinimumWidth(156)
        self.llm_cloud_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.llm_cloud_tab.clicked.connect(lambda _c=False: self._switch_llm_tab(1))
        self._llm_tab_group.addButton(self.llm_local_tab)
        self._llm_tab_group.addButton(self.llm_cloud_tab)
        self.llm_tab_bar.add_button(self.llm_local_tab)
        self.llm_tab_bar.add_button(self.llm_cloud_tab)
        llm_tab_row.addWidget(self.llm_tab_bar)
        llm_card.body.addLayout(llm_tab_row)

        self.llm_stack = FadeStackedWidget(backdrop=theme.SURFACE, radius=0.0)
        # 0: local LLM config page
        local_page = QWidget()
        local_layout = QVBoxLayout(local_page)
        local_layout.setContentsMargins(0, 4, 0, 0)
        local_layout.setSpacing(6)
        self.local_base_edit = QLineEdit()
        self.local_base_edit.setPlaceholderText("http://127.0.0.1:8081/v1")
        self.local_model_edit = QLineEdit()
        self.local_model_edit.setPlaceholderText("ggml-org/gemma-4-E2B-it-GGUF:Q4_0（可留空自动识别）")
        self.local_key_edit = self._password_field("可选，本地服务一般无需填写")
        self.local_script_edit = QLineEdit()
        self.local_script_edit.setPlaceholderText("可选：启动本地模型的 .bat 脚本")

        base_row = QHBoxLayout()
        base_lbl = QLabel("本地接口地址")
        base_lbl.setObjectName("Muted")
        base_row.addWidget(base_lbl)
        base_row.addStretch(1)
        self.local_base_edit.setFixedWidth(330)
        base_row.addWidget(self.local_base_edit)
        local_layout.addLayout(base_row)

        model_row = QHBoxLayout()
        model_lbl = QLabel("模型名称")
        model_lbl.setObjectName("Muted")
        model_row.addWidget(model_lbl)
        model_row.addStretch(1)
        self.local_model_edit.setFixedWidth(236)
        model_row.addWidget(self.local_model_edit)
        self.detect_model_button = make_button("检测模型", "ghost", icon_name="refresh")
        self.detect_model_button.clicked.connect(self._detect_local_models)
        model_row.addWidget(self.detect_model_button)
        local_layout.addLayout(model_row)

        key_row = QHBoxLayout()
        key_lbl = QLabel("API Key（可选）")
        key_lbl.setObjectName("Muted")
        key_row.addWidget(key_lbl)
        key_row.addStretch(1)
        self.local_key_edit.setFixedWidth(330)
        key_row.addWidget(self.local_key_edit)
        local_layout.addLayout(key_row)

        script_row = QHBoxLayout()
        script_lbl = QLabel("启动脚本")
        script_lbl.setObjectName("Muted")
        script_row.addWidget(script_lbl)
        script_row.addStretch(1)
        self.local_script_edit.setFixedWidth(182)
        script_row.addWidget(self.local_script_edit)
        script_browse = make_button("选择…", "ghost")
        script_browse.clicked.connect(self._choose_local_script)
        script_row.addWidget(script_browse)
        self.launch_local_button = make_button("启动服务", "soft", icon_name="play")
        self.launch_local_button.clicked.connect(self._launch_local_service)
        script_row.addWidget(self.launch_local_button)
        local_layout.addLayout(script_row)

        local_note = QLabel(
            "支持 llama.cpp、Ollama、LM Studio 等本地 OpenAI 兼容服务（默认已填好 8081 端口 Gemma 4 E2B）。"
        )
        local_note.setObjectName("Faint")
        local_note.setWordWrap(True)
        local_layout.addWidget(local_note)
        self.llm_stack.addWidget(local_page)

        # 1: cloud LLM config page
        openai_page = QWidget()
        openai_layout = QVBoxLayout(openai_page)
        openai_layout.setContentsMargins(0, 4, 0, 0)
        openai_layout.setSpacing(6)

        self.cloud_preset_combo = StyledComboBox()
        for preset_key, (preset_label, *_) in CLOUD_API_PRESETS.items():
            self.cloud_preset_combo.addItem(preset_label, preset_key)
        self.cloud_preset_combo.activated.connect(self._cloud_preset_selected)

        self.openai_format_combo = StyledComboBox()
        for fmt_key, fmt_label in CLOUD_API_FORMATS.items():
            self.openai_format_combo.addItem(fmt_label, fmt_key)
        self.openai_format_combo.currentIndexChanged.connect(self._cloud_format_changed)

        self.base_edit = QLineEdit()
        self.base_edit.setPlaceholderText("https://api.deepseek.com/v1")
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("deepseek-chat")
        self.openai_key_edit = self._password_field("sk-…")
        for label_text, field in (
            ("服务预设", self.cloud_preset_combo),
            ("API 格式", self.openai_format_combo),
            ("接口地址", self.base_edit),
            ("模型名称", self.model_edit),
            ("API Key", self.openai_key_edit),
        ):
            row = QHBoxLayout()
            label = QLabel(label_text)
            label.setObjectName("Muted")
            row.addWidget(label)
            row.addStretch(1)
            field.setFixedWidth(330)
            row.addWidget(field)
            openai_layout.addLayout(row)
        openai_note = QLabel(
            "支持 DeepSeek、通义千问、智谱 GLM、Kimi、硅基流动、OpenAI、Anthropic Claude（/v1/messages）与 Google Gemini 原生格式；Key 只保存在本机。"
        )
        openai_note.setObjectName("Faint")
        openai_note.setWordWrap(True)
        openai_layout.addWidget(openai_note)
        self.llm_stack.addWidget(openai_page)
        llm_card.body.addWidget(self.llm_stack)

        test_row = QHBoxLayout()
        self.test_button = make_button("测试翻译连接", "ghost", icon_name="refresh")
        self.test_button.clicked.connect(lambda: self._test("translate"))
        test_row.addWidget(self.test_button)
        self.test_polish_button = make_button("测试润色接口", "ghost", icon_name="wand")
        self.test_polish_button.clicked.connect(lambda: self._test("polish"))
        test_row.addWidget(self.test_polish_button)
        self.test_status = QLabel("")
        self.test_status.setObjectName("Muted")
        self.test_status.setWordWrap(True)
        test_row.addWidget(self.test_status, 1)
        llm_card.body.addLayout(test_row)
        self.content_layout.addWidget(llm_card)

        # ------------------------------------------------------------ capture
        capture_card = Card(padding=18, spacing=10)
        capture_title = QLabel("快捷键与取词")
        capture_title.setObjectName("SectionTitle")
        capture_card.body.addWidget(capture_title)
        capture_hint = QLabel("在浏览器、PDF 阅读器、Word 或其他应用里选中文字，然后按快捷键；容易冲突时可换方案或设置自动避让。")
        capture_hint.setObjectName("Muted")
        capture_hint.setWordWrap(True)
        capture_card.body.addWidget(capture_hint)
        capture_card.body.addWidget(Hairline())

        preset_hk_row = self._setting_row(
            "防冲突快捷键方案",
            "一键切换三修饰键、鼠标侧键等不易与 IDE / CAD / Word 冲突的组合。",
        )
        self.hotkey_preset_combo = StyledComboBox()
        self.hotkey_preset_combo.setFixedWidth(246)
        self.hotkey_preset_combo.addItem("一键切换防冲突方案…", "")
        for p_key, p_label, *_ in HOTKEY_PRESETS:
            self.hotkey_preset_combo.addItem(p_label, p_key)
        self.hotkey_preset_combo.activated.connect(self._hotkey_preset_selected)
        preset_hk_row.addWidget(self.hotkey_preset_combo)
        capture_card.body.addLayout(preset_hk_row)

        hotkey_row = self._setting_row(
            "翻译快捷键",
            "点击输入框后直接按下键盘组合键或鼠标键；按 Backspace 或点右侧 × 可停用。",
        )
        self.hotkey_edit = HotkeyEdit()
        self.hotkey_edit.capture_started.connect(self.hotkey_capture_started)
        self.hotkey_edit.capture_finished.connect(self.hotkey_capture_finished)
        hotkey_clear = icon_button("close", "停用此快捷键", size=14)
        hotkey_clear.clicked.connect(lambda _c=False: self._clear_hotkey_edit(self.hotkey_edit))
        hotkey_row.addWidget(self.hotkey_edit)
        hotkey_row.addWidget(hotkey_clear)
        capture_card.body.addLayout(hotkey_row)

        polish_hotkey_row = self._setting_row(
            "划词润色快捷键",
            "在任意应用中选中中文或英文内容后按下，调用本地/AI 模型改写润色。",
        )
        self.polish_hotkey_edit = HotkeyEdit()
        self.polish_hotkey_edit.capture_started.connect(self.hotkey_capture_started)
        self.polish_hotkey_edit.capture_finished.connect(self.hotkey_capture_finished)
        polish_clear = icon_button("close", "停用此快捷键", size=14)
        polish_clear.clicked.connect(lambda _c=False: self._clear_hotkey_edit(self.polish_hotkey_edit))
        polish_hotkey_row.addWidget(self.polish_hotkey_edit)
        polish_hotkey_row.addWidget(polish_clear)
        capture_card.body.addLayout(polish_hotkey_row)

        ocr_hotkey_row = self._setting_row(
            "截图 OCR 快捷键",
            "支持键盘组合键或鼠标快捷键；按下后框选屏幕图片识别文字。",
        )
        self.ocr_hotkey_edit = HotkeyEdit()
        self.ocr_hotkey_edit.capture_started.connect(self.hotkey_capture_started)
        self.ocr_hotkey_edit.capture_finished.connect(self.hotkey_capture_finished)
        ocr_clear = icon_button("close", "停用此快捷键", size=14)
        ocr_clear.clicked.connect(lambda _c=False: self._clear_hotkey_edit(self.ocr_hotkey_edit))
        ocr_hotkey_row.addWidget(self.ocr_hotkey_edit)
        ocr_hotkey_row.addWidget(ocr_clear)
        capture_card.body.addLayout(ocr_hotkey_row)

        self.hotkey_conflict_hint = QLabel("")
        self.hotkey_conflict_hint.setObjectName("Faint")
        self.hotkey_conflict_hint.setWordWrap(True)
        capture_card.body.addWidget(self.hotkey_conflict_hint)
        capture_card.body.addWidget(Hairline())

        exclude_row = self._setting_row(
            "在这些软件中自动暂停快捷键",
            "填写进程名（逗号分隔），切换到这些软件时自动释放快捷键，切回阅读器自动恢复。也可在托盘菜单一键添加当前软件。",
        )
        self.excluded_apps_edit = QLineEdit()
        self.excluded_apps_edit.setPlaceholderText("例如：code.exe, photoshop.exe, acad.exe")
        self.excluded_apps_edit.setFixedWidth(246)
        self.add_excluded_button = make_button("快速添加 ▾", "ghost")
        self.add_excluded_button.clicked.connect(self._open_excluded_app_menu)
        exclude_row.addWidget(self.excluded_apps_edit)
        exclude_row.addWidget(self.add_excluded_button)
        capture_card.body.addLayout(exclude_row)
        capture_card.body.addWidget(Hairline())

        self.auto_select_switch = ToggleSwitch()
        capture_card.body.addLayout(
            self._switch_row(
                "自动识别划词",
                "在任意应用中拖选文字后，自动弹出翻译卡片。",
                self.auto_select_switch,
            )
        )
        self.show_orb_switch = ToggleSwitch()
        capture_card.body.addLayout(
            self._switch_row(
                "显示桌面悬浮球",
                "悬浮在屏幕边缘，单击翻译选区，右键可开始温故。",
                self.show_orb_switch,
            )
        )
        self.auto_save_switch = ToggleSwitch()
        capture_card.body.addLayout(
            self._switch_row(
                "自动收入生词本",
                "每次翻译完成后直接收藏，不必再点按钮。",
                self.auto_save_switch,
            )
        )
        self.auto_save_words_only_switch = ToggleSwitch()
        self.auto_save_switch.toggled.connect(self.auto_save_words_only_switch.setEnabled)
        capture_card.body.addLayout(
            self._switch_row(
                "仅自动收藏单词与短语",
                "关闭长句自动入库：划译长段落时只在弹窗显示，需要收藏再手动点击按钮。",
                self.auto_save_words_only_switch,
            )
        )
        self.auto_start_switch = ToggleSwitch()
        capture_card.body.addLayout(
            self._switch_row(
                "开机自启动",
                "开机后静默启动到系统托盘，随手划词翻译与按遗忘曲线温故。",
                self.auto_start_switch,
            )
        )
        self.content_layout.addWidget(capture_card)

        # ------------------------------------------------------------ review
        review_card = Card(padding=18, spacing=10)
        review_title = QLabel("温故与界面")
        review_title.setObjectName("SectionTitle")
        review_card.body.addWidget(review_title)
        review_hint = QLabel("拾词会按记忆曲线安排下次出现的时间，并在合适的间隔里把词卡浮到屏幕上。")
        review_hint.setObjectName("Muted")
        review_hint.setWordWrap(True)
        review_card.body.addWidget(review_hint)
        review_card.body.addWidget(Hairline())

        interval_row = self._setting_row(
            "冷却间隔",
            "两轮自动落词之间的最小间隔；词条按遗忘曲线到期后会自动在屏幕边角落下（每次 1–3 个）。",
        )
        self.interval_spin = StyledSpinBox()
        self.interval_spin.setRange(2, 240)
        self.interval_spin.setSuffix(" 分钟")
        self.interval_spin.setFixedWidth(130)
        interval_row.addWidget(self.interval_spin)
        review_card.body.addLayout(interval_row)

        batch_row = self._setting_row("每组数量", "界面复习每组词数；落词悬浮自动控制为每次 1–3 个。")
        self.batch_spin = StyledSpinBox()
        self.batch_spin.setRange(1, 20)
        self.batch_spin.setSuffix(" 个")
        self.batch_spin.setFixedWidth(130)
        batch_row.addWidget(self.batch_spin)
        review_card.body.addLayout(batch_row)

        self.review_auto_rain_switch = ToggleSwitch()
        review_card.body.addLayout(
            self._switch_row(
                "定时落词悬浮提醒",
                "到点时在桌面轻轻飘落待复习词块；关闭后仍可手动在“温故”页进行界面或落词复习。",
                self.review_auto_rain_switch,
            )
        )
        self.reduce_motion_switch = ToggleSwitch()
        review_card.body.addLayout(
            self._switch_row(
                "减少界面动效",
                "关闭页面切换、弹窗与背景粒子动画，适合远程桌面或低性能设备。",
                self.reduce_motion_switch,
            )
        )
        self.content_layout.addWidget(review_card)

        # ------------------------------------------------------------ privacy & data
        data_card = Card(padding=18, spacing=10)
        data_title = QLabel("隐私与数据")
        data_title.setObjectName("SectionTitle")
        data_card.body.addWidget(data_title)
        privacy_text = QLabel(
            "所有词条、笔记和翻译记录只保存在本机，不上传阅读历史。"
            "仅在调用在线翻译或润色时，才将当前选中的文本发送给你选择的翻译服务。"
        )
        privacy_text.setObjectName("Muted")
        privacy_text.setWordWrap(True)
        data_card.body.addWidget(privacy_text)
        path_label = QLabel("词库与设置位置：%APPDATA%\\Shici")
        path_label.setObjectName("Faint")
        path_label.setToolTip(str(app_data_dir()))
        path_label.setWordWrap(True)
        data_card.body.addWidget(path_label)
        data_card.body.addWidget(Hairline())

        data_row = QHBoxLayout()
        open_folder = make_button("打开数据文件夹", "ghost", icon_name="external")
        open_folder.clicked.connect(self._open_folder)
        data_row.addWidget(open_folder)
        data_row.addStretch(1)
        about_meta = QLabel(f"{APP_NAME} · v{VERSION} · 读到哪里，就把哪里留下。")
        about_meta.setObjectName("Faint")
        data_row.addWidget(about_meta)
        data_card.body.addLayout(data_row)

        data_card.body.addWidget(Hairline())
        danger_row = QHBoxLayout()
        danger_note = QLabel("危险操作：清空后不可恢复。")
        danger_note.setObjectName("Faint")
        danger_row.addWidget(danger_note)
        danger_row.addStretch(1)
        clear_button = make_button("清空生词本…", "danger", icon_name="trash", icon_color=theme.DANGER)
        clear_button.clicked.connect(self._clear_data)
        danger_row.addWidget(clear_button)
        data_card.body.addLayout(danger_row)
        self.content_layout.addWidget(data_card)
        self.content_layout.addStretch(1)
        self._section_cards = [translation_card, llm_card, capture_card, review_card, data_card]

        self._wire_dirty_signals()

        root.addWidget(Hairline())
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 2, 0, 0)
        self.save_status = QLabel("")
        self.save_status.setObjectName("SaveStatusPill")
        self.save_status.setVisible(False)
        footer.addWidget(self.save_status, 0, Qt.AlignmentFlag.AlignVCenter)
        footer.addStretch(1)
        self.save_button = make_button("保存设置", "primary")
        self.save_button.clicked.connect(lambda: self.save())
        footer.addWidget(self.save_button)
        root.addLayout(footer)

        self.load()

    # ------------------------------------------------------------------ helpers
    def _password_field(self, placeholder: str) -> QLineEdit:
        field = QLineEdit()
        field.setPlaceholderText(placeholder)
        field.setEchoMode(QLineEdit.EchoMode.Password)
        action = QAction(icon("eye", theme.MUTED, 16), "显示/隐藏", field)
        action.setCheckable(True)
        action.triggered.connect(
            lambda checked: field.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        field.addAction(action, QLineEdit.ActionPosition.TrailingPosition)
        return field

    def _setting_row(self, title: str, description: str) -> QHBoxLayout:
        row = QHBoxLayout()
        text = QVBoxLayout()
        text.setSpacing(1)
        name = QLabel(title)
        name.setObjectName("Muted")
        desc = QLabel(description)
        desc.setObjectName("Faint")
        desc.setWordWrap(True)
        text.addWidget(name)
        text.addWidget(desc)
        row.addLayout(text, 1)
        return row

    def _switch_row(self, title: str, description: str, switch: ToggleSwitch) -> QHBoxLayout:
        row = self._setting_row(title, description)
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    def _scroll_to_section(self, index: int) -> None:
        if index < 0 or index >= len(self._section_cards):
            return
        card = self._section_cards[index]
        bar = self._scroll.verticalScrollBar()
        target = max(0, min(bar.maximum(), card.y() - 4))
        if self._scroll_anim is not None:
            try:
                self._scroll_anim.stop()
                self._scroll_anim.deleteLater()
            except RuntimeError:
                pass
            self._scroll_anim = None
        d = dur(Motion.BASE)
        if d == 0 or not self.isVisible() or bar.value() == target:
            bar.setValue(target)
            return
        self._scroll_programmatic = True
        anim = QPropertyAnimation(bar, b"value", self)
        anim.setDuration(d)
        anim.setStartValue(bar.value())
        anim.setEndValue(target)
        anim.setEasingCurve(Motion.OUT)
        anim.finished.connect(self._on_scroll_anim_finished)
        self._scroll_anim = anim
        anim.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)

    def _on_scroll_anim_finished(self) -> None:
        self._scroll_programmatic = False
        anim = self._scroll_anim
        self._scroll_anim = None
        if anim is not None:
            try:
                anim.deleteLater()
            except RuntimeError:
                pass

    def _sync_scroll_fade(self) -> None:
        if not hasattr(self, "_scroll_fade"):
            return
        vp = self._scroll.viewport()
        h = self._scroll_fade.height()
        self._scroll_fade.setGeometry(0, max(0, vp.height() - h), max(0, vp.width()), h)
        bar = self._scroll.verticalScrollBar()
        self._scroll_fade.setVisible(bar.maximum() > 0 and bar.value() < bar.maximum() - 2)
        self._scroll_fade.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_scroll_fade()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_scroll_fade()

    def _sync_section_from_scroll(self, value: int) -> None:
        self._sync_scroll_fade()
        if self._scroll_programmatic or not self._section_cards:
            return
        bar = self._scroll.verticalScrollBar()
        if bar.maximum() > 0 and value >= bar.maximum() - 4:
            active = len(self._section_cards) - 1
        else:
            active = 0
            for idx, card in enumerate(self._section_cards):
                if card.y() <= value + 40:
                    active = idx
        if 0 <= active < len(self._section_buttons):
            btn = self._section_buttons[active]
            if not btn.isChecked():
                btn.setChecked(True)

    def _wire_dirty_signals(self) -> None:
        for combo in (
            self.provider_combo,
            self.polish_provider_combo,
            self.polish_style_combo,
            self.polish_preset_combo,
            self.cloud_preset_combo,
            self.openai_format_combo,
        ):
            combo.currentIndexChanged.connect(self._mark_dirty)
        for edit in (
            self.email_edit,
            self.deepl_key_edit,
            self.polish_custom_edit,
            self.local_base_edit,
            self.local_model_edit,
            self.local_key_edit,
            self.local_script_edit,
            self.base_edit,
            self.model_edit,
            self.openai_key_edit,
            self.offline_path_edit,
            self.hotkey_edit,
            self.polish_hotkey_edit,
            self.ocr_hotkey_edit,
            self.excluded_apps_edit,
        ):
            edit.textChanged.connect(self._mark_dirty)
        for hk_edit in (self.hotkey_edit, self.polish_hotkey_edit, self.ocr_hotkey_edit):
            hk_edit.textChanged.connect(self._refresh_hotkey_conflict_hint)
        for switch in (
            self.offline_switch,
            self.polish_protect_switch,
            self.auto_select_switch,
            self.show_orb_switch,
            self.auto_save_switch,
            self.auto_save_words_only_switch,
            self.auto_start_switch,
            self.review_auto_rain_switch,
            self.reduce_motion_switch,
        ):
            switch.toggled.connect(self._mark_dirty)
        for spin in (self.interval_spin, self.batch_spin):
            spin.valueChanged.connect(self._mark_dirty)

    def _clear_hotkey_edit(self, edit: HotkeyEdit) -> None:
        edit.set_sequence("")
        self._refresh_hotkey_conflict_hint()
        self._mark_dirty()

    def _hotkey_preset_selected(self, index: int) -> None:
        key = str(self.hotkey_preset_combo.itemData(index) or "")
        if not key:
            return
        preset = next((p for p in HOTKEY_PRESETS if p[0] == key), None)
        if preset is None:
            return
        _, _label, tr_hk, pol_hk, ocr_hk = preset
        self.hotkey_edit.set_sequence(tr_hk)
        self.polish_hotkey_edit.set_sequence(pol_hk)
        self.ocr_hotkey_edit.set_sequence(ocr_hk)
        self._refresh_hotkey_conflict_hint()
        self._mark_dirty()
        self.hotkey_preset_combo.setCurrentIndex(0)

    def _open_excluded_app_menu(self) -> None:
        menu = QMenu(self)
        actions: dict[Any, str] = {}
        current = set(parse_excluded_apps(self.excluded_apps_edit.text()))
        for label, exe in COMMON_EXCLUDED_APPS:
            act = menu.addAction(
                icon("check", theme.MOSS, 14) if exe.lower() in current else icon("plus", theme.MUTED, 14),
                f"{label}（{exe}）",
            )
            actions[act] = exe
        chosen = menu.exec(
            self.add_excluded_button.mapToGlobal(self.add_excluded_button.rect().bottomLeft())
        )
        if chosen not in actions:
            return
        items = parse_excluded_apps(self.excluded_apps_edit.text())
        target = actions[chosen].lower()
        if target not in items:
            items.append(target)
        else:
            items = [i for i in items if i != target]
        self.excluded_apps_edit.setText(", ".join(items))

    def _refresh_hotkey_conflict_hint(self, *_args: Any) -> None:
        if not hasattr(self, "hotkey_conflict_hint"):
            return
        active = [
            (label, edit.sequence())
            for label, edit in (
                ("翻译", self.hotkey_edit),
                ("润色", self.polish_hotkey_edit),
                ("OCR", self.ocr_hotkey_edit),
            )
            if edit.sequence()
        ]
        if not active:
            self.hotkey_conflict_hint.setObjectName("Faint")
            self.hotkey_conflict_hint.setText("所有全局快捷键已停用，仍可通过悬浮球或托盘触发。")
        else:
            risky = [
                f"{label}（{format_hotkey(seq)}）"
                for label, seq in active
                if is_conflict_prone_hotkey(seq)
            ]
            if risky:
                self.hotkey_conflict_hint.setObjectName("PopupStatusError")
                self.hotkey_conflict_hint.setText(
                    f"注意：{'、'.join(risky)} 为单修饰键，在 IDE / CAD / Word 等软件中容易冲突。"
                    "建议使用上方防冲突方案，或在下方添加排除软件。"
                )
            else:
                self.hotkey_conflict_hint.setObjectName("Faint")
                self.hotkey_conflict_hint.setText("当前快捷键冲突风险低。")
        self.hotkey_conflict_hint.style().unpolish(self.hotkey_conflict_hint)
        self.hotkey_conflict_hint.style().polish(self.hotkey_conflict_hint)

    def _mark_dirty(self, *_args: Any) -> None:
        if self._loading:
            return
        self._save_timer.stop()
        self.save_status.setProperty("dirty", "true")
        self.save_status.style().unpolish(self.save_status)
        self.save_status.style().polish(self.save_status)
        self.save_status.setText("有未保存的更改")
        self.save_status.setVisible(True)

    @staticmethod
    def _fit_stack_height(
        stack: FadeStackedWidget,
        index: int,
        *,
        minimum: int = 44,
        animate: bool = True,
    ) -> None:
        old_index = stack.currentIndex()
        old_height = stack.height()
        target_height = minimum
        for i in range(stack.count()):
            widget = stack.widget(i)
            if widget is not None:
                widget.setSizePolicy(
                    QSizePolicy.Policy.Preferred,
                    QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored,
                )
                if i == index:
                    if stack.width() > 0 and widget.width() != stack.width():
                        widget.resize(stack.width(), max(1, widget.height()))
                    if widget.layout() is not None:
                        widget.layout().activate()
                    target_height = max(minimum, widget.sizeHint().height())

        stop_anim(stack, "_height_anim")
        d = dur(Motion.BASE) if animate else 0
        if d > 0 and stack.isVisible():
            if index != old_index:
                stack.fade_to(index, direction=0)
            if old_height > 0 and old_height != target_height:
                anim = QVariantAnimation(stack)
                anim.setDuration(d)
                anim.setStartValue(float(old_height))
                anim.setEndValue(float(target_height))
                anim.setEasingCurve(Motion.OUT)
                stack_ref = weakref.ref(stack)
                anim_ref = weakref.ref(anim)

                def _step(val: Any) -> None:
                    s = stack_ref()
                    if s is not None:
                        s.setFixedHeight(int(round(float(val))))

                def _finish() -> None:
                    s = stack_ref()
                    a = anim_ref()
                    if s is not None:
                        if getattr(s, "_height_anim", None) is a:
                            s._height_anim = None  # type: ignore[attr-defined]
                        s.setFixedHeight(target_height)
                        s.updateGeometry()
                    if a is not None:
                        try:
                            a.deleteLater()
                        except RuntimeError:
                            pass

                anim.valueChanged.connect(_step)
                anim.finished.connect(_finish)
                stack._height_anim = anim  # type: ignore[attr-defined]
                anim.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)
            else:
                stack.setFixedHeight(target_height)
                stack.updateGeometry()
        else:
            stack.setCurrentIndex(index)
            stack.setFixedHeight(target_height)
            stack.updateGeometry()

    def _switch_llm_tab(self, index: int) -> None:
        tab_index = 1 if index == 1 else 0
        self.llm_local_tab.setChecked(tab_index == 0)
        self.llm_cloud_tab.setChecked(tab_index == 1)
        self._fit_stack_height(
            self.llm_stack,
            tab_index,
            minimum=110,
            animate=not self._loading,
        )

    def _cloud_ready_from_ui(self) -> bool:
        url = self.base_edit.text().strip()
        model = self.model_edit.text().strip()
        key = self.openai_key_edit.text().strip()
        return bool(url and model and (key or is_local_endpoint(url)))

    def _effective_polish_route(self, provider: str, polish_src: str) -> str:
        if polish_src in {"local", "cloud"}:
            return polish_src
        if provider == "openai":
            return "cloud"
        if provider == "local":
            return "local"
        return "cloud" if self._cloud_ready_from_ui() else "local"

    def _provider_changed(self) -> None:
        value = self.provider_combo.currentData()
        index = {"mymemory": 0, "local": 1, "openai": 2, "deepl": 3}.get(value, 0)
        self._fit_stack_height(
            self.provider_stack,
            index,
            minimum=42,
            animate=not self._loading,
        )
        # Legacy implicit local/cloud values follow the translation source; never
        # silently override a source the user explicitly pinned in the dropdown.
        if not self._loading and value == "openai" and not self._polish_pin_explicit:
            self._set_combo_data("auto", self.polish_provider_combo)
        if value == "local":
            self._switch_llm_tab(0)
        elif value == "openai":
            self._switch_llm_tab(1)
        elif not self._loading:
            self._polish_provider_changed()

    def _polish_provider_changed(self) -> None:
        provider = self.provider_combo.currentData() or "mymemory"
        polish_src = self.polish_provider_combo.currentData() or "auto"
        if not self._loading:
            self._polish_pin_explicit = polish_src in {"local", "cloud"}
        route = self._effective_polish_route(provider, polish_src)
        self._switch_llm_tab(1 if route == "cloud" else 0)

    def _cloud_preset_selected(self) -> None:
        preset_key = self.cloud_preset_combo.currentData()
        preset = CLOUD_API_PRESETS.get(preset_key)
        if not preset or preset_key == "custom":
            return
        _, fmt, url, model = preset
        self._set_combo_data(fmt, self.openai_format_combo)
        if url:
            self.base_edit.setText(url)
        if model:
            self.model_edit.setText(model)

    def _cloud_format_changed(self) -> None:
        fmt = self.openai_format_combo.currentData() or "openai"
        if fmt == "anthropic":
            self.base_edit.setPlaceholderText("https://api.anthropic.com")
            self.model_edit.setPlaceholderText("claude-sonnet-4-20250514")
            self.openai_key_edit.setPlaceholderText("sk-ant-…")
        elif fmt == "gemini":
            self.base_edit.setPlaceholderText("https://generativelanguage.googleapis.com/v1beta")
            self.model_edit.setPlaceholderText("gemini-2.5-flash")
            self.openai_key_edit.setPlaceholderText("AIza…")
        else:
            self.base_edit.setPlaceholderText("https://api.deepseek.com/v1")
            self.model_edit.setPlaceholderText("deepseek-chat")
            self.openai_key_edit.setPlaceholderText("sk-…")

    def _set_combo_data(self, data: str, combo: QComboBox | None = None) -> None:
        target = combo or self.provider_combo
        index = target.findData(data)
        target.setCurrentIndex(index if index >= 0 else 0)

    def _set_test_status(self, message: str, *, error: bool = False) -> None:
        self.test_status.setObjectName("PopupStatusError" if error else "Muted")
        self.test_status.setText(message)
        self.test_status.style().unpolish(self.test_status)
        self.test_status.style().polish(self.test_status)
        if message and self.isVisible():
            fade_in_widget(self.test_status, duration=Motion.FAST, start=0.0)

    def _clear_save_status(self) -> None:
        self.save_status.setText("")
        self.save_status.setVisible(False)

    def _choose_local_script(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择本地模型启动脚本",
            str(Path(self.local_script_edit.text().strip()).parent) if self.local_script_edit.text().strip() else "",
            "批处理脚本 (*.bat *.cmd);;所有文件 (*.*)",
        )
        if path:
            self.local_script_edit.setText(path)

    def _detect_local_models(self) -> None:
        base_url = self.local_base_edit.text().strip()
        if not base_url.startswith(("http://", "https://")):
            InfoDialog.show_message(self, "接口地址不正确", "本地接口地址需要以 http:// 或 https:// 开头。")
            return
        self.detect_model_button.setEnabled(False)
        self._set_test_status("正在检测本地模型…")
        self._detect_thread = _DetectModelsThread(
            Translator(self.db), base_url, self.local_key_edit.text().strip(), self
        )
        self._detect_thread.finished_models.connect(self._detect_models_finished)
        self._detect_thread.start()

    def _detect_models_finished(self, ok: bool, models: list, message: str) -> None:
        self.detect_model_button.setEnabled(True)
        self._detect_thread = None
        if ok and models:
            self.local_model_edit.setText(str(models[0]))
            self._set_test_status(f"已检测到本地模型：{models[0]}")
        elif ok:
            self._set_test_status("接口已连通，但未返回模型列表", error=True)
        else:
            self._set_test_status(f"未检测到本地服务：{message[:90]}", error=True)

    def _launch_local_service(self) -> None:
        script_path = self.local_script_edit.text().strip()
        if not script_path or not Path(script_path).is_file():
            InfoDialog.show_message(self, "未找到启动脚本", "请先选择有效的本地模型启动脚本（.bat / .cmd）。")
            return
        base_url = self.local_base_edit.text().strip() or "http://127.0.0.1:8081/v1"
        self.launch_local_button.setEnabled(False)
        self._set_test_status("正在启动本地模型服务…")
        self._launch_thread = _LaunchLocalThread(
            Translator(self.db), script_path, base_url, self.local_key_edit.text().strip(), self
        )
        self._launch_thread.finished_launch.connect(self._launch_local_finished)
        self._launch_thread.start()

    def _launch_local_finished(self, ok: bool, models: list, message: str) -> None:
        self.launch_local_button.setEnabled(True)
        self._launch_thread = None
        if ok and models:
            if not self.local_model_edit.text().strip():
                self.local_model_edit.setText(str(models[0]))
            self._set_test_status(f"{message} · {models[0]}")
        else:
            self._set_test_status(message[:100], error=not ok)

    def _polish_domain_selected(self) -> None:
        key = self.polish_preset_combo.currentData() or ""
        preset = POLISH_DOMAIN_PRESETS.get(key)
        if not preset:
            return
        self.polish_custom_edit.setText(preset[1])

    def _auto_find_dict(self) -> None:
        found = OfflineDictionary().discover_ecdict()
        if found is None:
            InfoDialog.show_message(
                self,
                "未发现 ECDICT 词典",
                f"可将下载好的 stardict.db 放入以下任意位置后再次点击「自动查找」：\n\n• {app_data_dir()}\n• 软件目录 assets/dict/\n• 当前用户的「下载」文件夹",
            )
            return
        self.offline_path_edit.setText(str(found))
        self._refresh_dict_status()

    def _refresh_dict_status(self) -> None:
        path = self.offline_path_edit.text().strip()
        try:
            info = OfflineDictionary().inspect(path) if path else {"count": OfflineDictionary().count("")}
            count = int(info.get("count", 0))
        except Exception:
            count = 0
        if path:
            self.dict_status.setText(
                f"扩展词典已连接 · {count:,} 词条" if count else "扩展词典无法读取，请检查文件"
            )
        else:
            found = OfflineDictionary().discover_ecdict()
            if found is not None:
                ext_cnt = OfflineDictionary().count(str(found))
                self.dict_status.setText(f"自动发现 ECDICT · {ext_cnt:,} 词条 ({found.name})")
            else:
                self.dict_status.setText(f"内置 FreeDict · {count:,} 词条（可挂载 ECDICT stardict.db 扩充）")

    def _choose_dict(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 ECDICT / StarDict 数据库",
            "",
            "SQLite 词典 (*.db *.sqlite);;所有文件 (*.*)",
        )
        if not path:
            return
        self.offline_path_edit.setText(path)
        self._refresh_dict_status()
        if OfflineDictionary().count(path) <= 0:
            InfoDialog.show_message(
                self,
                "词典无法读取",
                "这个文件里没有找到 stardict 或 entries 词条表。\n"
                "请选择 ECDICT 的 stardict.db 文件。",
            )

    # ------------------------------------------------------------------ load/save
    def load(self) -> None:
        self._loading = True
        try:
            settings = self.db.all_settings()
            self._set_combo_data(settings.get("provider", "mymemory"))
            self.email_edit.setText(settings.get("mymemory_email", ""))
            self.local_base_edit.setText(settings.get("local_base_url", "http://127.0.0.1:8081/v1"))
            self.local_model_edit.setText(settings.get("local_model", "ggml-org/gemma-4-E2B-it-GGUF:Q4_0"))
            self.local_key_edit.setText(settings.get("local_api_key", ""))
            self.local_script_edit.setText(
                settings.get("local_start_script", r"E:\Yolo\Qwen3.5_0.8B\llama.cpp\start-gemma4-e2b.bat")
            )
            self._set_combo_data(settings.get("cloud_preset", "deepseek"), self.cloud_preset_combo)
            self._set_combo_data(settings.get("openai_format", "openai"), self.openai_format_combo)
            self._cloud_format_changed()
            self.base_edit.setText(settings.get("openai_base_url", "https://api.deepseek.com/v1"))
            self.model_edit.setText(settings.get("openai_model", "deepseek-chat"))
            self.openai_key_edit.setText(settings.get("openai_api_key", ""))
            self.deepl_key_edit.setText(settings.get("deepl_api_key", ""))
            stored_polish = (settings.get("polish_provider", "auto") or "auto").strip().lower()
            if stored_polish not in {"auto", "local", "cloud"}:
                stored_polish = "auto"
            if stored_polish in {"local", "cloud"} and not polish_provider_is_explicit(
                self.db, stored_polish
            ):
                stored_polish = "auto"
            self._polish_pin_explicit = stored_polish in {"local", "cloud"}
            self._set_combo_data(stored_polish, self.polish_provider_combo)
            self._set_combo_data(settings.get("polish_style", "fluent"), self.polish_style_combo)
            self.polish_protect_switch.setChecked(self.db.get_bool("polish_protect_markup", True))
            custom_prompt = settings.get("polish_custom_prompt", "")
            self.polish_custom_edit.setText(custom_prompt)
            matched_preset = ""
            for p_key, (_, p_prompt) in POLISH_DOMAIN_PRESETS.items():
                if p_key and p_prompt == custom_prompt.strip():
                    matched_preset = p_key
                    break
            self._set_combo_data(matched_preset, self.polish_preset_combo)
            self._provider_changed()
            self._polish_provider_changed()
            raw_tr_hk = settings.get("hotkey", "Alt+Q")
            raw_pol_hk = settings.get("polish_hotkey", "Alt+E")
            raw_ocr_hk = settings.get("ocr_hotkey", "Alt+O")
            self.hotkey_edit.set_sequence("" if raw_tr_hk is None else str(raw_tr_hk))
            self.polish_hotkey_edit.set_sequence("" if raw_pol_hk is None else str(raw_pol_hk))
            self.ocr_hotkey_edit.set_sequence("" if raw_ocr_hk is None else str(raw_ocr_hk))
            self.excluded_apps_edit.setText(settings.get("hotkey_excluded_apps", ""))
            self._refresh_hotkey_conflict_hint()
            self.offline_switch.setChecked(self.db.get_bool("offline_dict", True))
            self.offline_path_edit.setText(settings.get("offline_dict_path", ""))
            self._refresh_dict_status()
            self.auto_select_switch.setChecked(self.db.get_bool("auto_select", False))
            self.show_orb_switch.setChecked(self.db.get_bool("show_orb", True))
            self.reduce_motion_switch.setChecked(self.db.get_bool("reduce_motion", False))
            auto_save = self.db.get_bool("auto_save", True)
            self.auto_save_switch.setChecked(auto_save)
            self.auto_save_words_only_switch.setChecked(self.db.get_bool("auto_save_words_only", True))
            self.auto_save_words_only_switch.setEnabled(auto_save)
            self.auto_start_switch.setChecked(
                is_autostart_enabled() or self.db.get_bool("auto_start", False)
            )
            self.interval_spin.setValue(self.db.get_int("review_interval_min", 30))
            self.batch_spin.setValue(self.db.get_int("review_batch_size", 5))
            self.review_auto_rain_switch.setChecked(self.db.get_bool("review_auto_rain", True))
        finally:
            self._loading = False
        self._save_timer.stop()
        self.save_status.setProperty("dirty", "false")
        self.save_status.style().unpolish(self.save_status)
        self.save_status.style().polish(self.save_status)
        self.save_status.setVisible(False)
        self._sync_section_from_scroll(self._scroll.verticalScrollBar().value())

    def _collect(self) -> dict[str, Any]:
        return {
            "provider": self.provider_combo.currentData(),
            "target_lang": "zh-CN",
            "polish_provider": self.polish_provider_combo.currentData() or "auto",
            "polish_style": self.polish_style_combo.currentData() or "fluent",
            "polish_protect_markup": self.polish_protect_switch.isChecked(),
            "polish_custom_prompt": self.polish_custom_edit.text().strip(),
            "hotkey": self.hotkey_edit.sequence(),
            "polish_hotkey": self.polish_hotkey_edit.sequence(),
            "ocr_hotkey": self.ocr_hotkey_edit.sequence(),
            "hotkey_excluded_apps": ", ".join(parse_excluded_apps(self.excluded_apps_edit.text())),
            "offline_dict": self.offline_switch.isChecked(),
            "offline_dict_path": self.offline_path_edit.text().strip(),
            "auto_select": self.auto_select_switch.isChecked(),
            "auto_start": self.auto_start_switch.isChecked(),
            "show_orb": self.show_orb_switch.isChecked(),
            "reduce_motion": self.reduce_motion_switch.isChecked(),
            "auto_save": self.auto_save_switch.isChecked(),
            "auto_save_words_only": self.auto_save_words_only_switch.isChecked(),
            "review_interval_min": self.interval_spin.value(),
            "review_batch_size": self.batch_spin.value(),
            "review_auto_rain": self.review_auto_rain_switch.isChecked(),
            "mymemory_email": self.email_edit.text().strip(),
            "local_base_url": self.local_base_edit.text().strip(),
            "local_model": self.local_model_edit.text().strip(),
            "local_api_key": self.local_key_edit.text().strip(),
            "local_start_script": self.local_script_edit.text().strip(),
            "cloud_preset": self.cloud_preset_combo.currentData() or "custom",
            "openai_format": self.openai_format_combo.currentData() or "openai",
            "openai_base_url": self.base_edit.text().strip(),
            "openai_model": self.model_edit.text().strip(),
            "openai_api_key": self.openai_key_edit.text().strip(),
            "deepl_api_key": self.deepl_key_edit.text().strip(),
        }

    def save(self, show_message: bool = True) -> bool:
        values = self._collect()
        provider = values["provider"]
        polish_src = values["polish_provider"]
        effective_polish = self._effective_polish_route(provider, polish_src)
        need_local = provider == "local" or effective_polish == "local"
        need_cloud = provider == "openai" or effective_polish == "cloud"
        if need_local:
            if not values["local_base_url"].startswith(("http://", "https://")):
                InfoDialog.show_message(self, "接口地址不正确", "本地接口地址需要以 http:// 或 https:// 开头。")
                return False
        if need_cloud:
            if not values["openai_api_key"] and not is_local_endpoint(values["openai_base_url"]):
                InfoDialog.show_message(self, "还差一个 Key", "使用云端大模型前，请先填写 API Key。")
                return False
            if not values["openai_base_url"].startswith(("http://", "https://")):
                InfoDialog.show_message(self, "接口地址不正确", "接口地址需要以 http:// 或 https:// 开头。")
                return False
            if not values["openai_model"]:
                InfoDialog.show_message(self, "还差模型名称", "请填写要调用的模型名称。")
                return False
        if provider == "deepl" and not values["deepl_api_key"]:
            InfoDialog.show_message(self, "还差一个 Key", "使用 DeepL 前，请先填写 API Key。")
            return False
        for key, label in (
            ("hotkey", "翻译快捷键"),
            ("polish_hotkey", "润色快捷键"),
            ("ocr_hotkey", "OCR 快捷键"),
        ):
            if values[key] and not is_valid_hotkey(values[key]):
                InfoDialog.show_message(
                    self,
                    f"{label}不可用",
                    "请使用修饰键+按键（或 F1-F24），或鼠标中键 / 侧键 / 修饰键+鼠标键；不需要可留空停用。",
                )
                return False
        seen_hotkeys: set[str] = set()
        for key in ("hotkey", "polish_hotkey", "ocr_hotkey"):
            if not values[key]:
                continue
            norm = normalize_hotkey(values[key]).lower()
            if norm in seen_hotkeys:
                InfoDialog.show_message(self, "快捷键重复", "翻译、润色和截图 OCR 需要不同的快捷键。")
                return False
            seen_hotkeys.add(norm)
        for key, value in values.items():
            self.db.set_setting(key, value)
        self.saved.emit(values)
        if show_message:
            self.save_status.setProperty("dirty", "false")
            self.save_status.style().unpolish(self.save_status)
            self.save_status.style().polish(self.save_status)
            self.save_status.setText("✓ 设置已保存")
            self.save_status.setVisible(True)
            if self.isVisible():
                fade_in_widget(self.save_status, duration=Motion.FAST, start=0.0)
            self._save_timer.start(2200)
        return True

    # ------------------------------------------------------------------ actions
    def _test(self, mode: str = "translate") -> None:
        # Test the currently visible interface tab, not the saved provider settings.
        cloud_active = self.llm_stack.currentIndex() == 1
        if cloud_active:
            base_url = self.base_edit.text().strip()
            api_key = self.openai_key_edit.text().strip()
            model = self.model_edit.text().strip()
            api_format = str(self.openai_format_combo.currentData() or "openai").strip().lower()
            if api_format not in CLOUD_API_FORMATS:
                api_format = "openai"
            is_local = is_local_endpoint(base_url)
            target_label = "云端 API"
            if not base_url.startswith(("http://", "https://")):
                self._set_test_status("连接失败：请先填写以 http:// 或 https:// 开头的云端接口地址", error=True)
                return
            if not is_local and not api_key:
                self._set_test_status("连接失败：请先填写云端 API Key", error=True)
                return
            if not model:
                self._set_test_status("连接失败：请先填写云端模型名称", error=True)
                return
        else:
            base_url = self.local_base_edit.text().strip()
            api_key = self.local_key_edit.text().strip()
            model = self.local_model_edit.text().strip()
            api_format = "openai"
            is_local = True
            target_label = "本地模型"
            if not base_url:
                base_url = "http://127.0.0.1:8081/v1"
            if not base_url.startswith(("http://", "https://")):
                self._set_test_status("连接失败：请先填写以 http:// 或 https:// 开头的本地接口地址", error=True)
                return
        self.test_button.setEnabled(False)
        self.test_polish_button.setEnabled(False)
        action = "润色" if mode == "polish" else "翻译"
        self._set_test_status(f"正在测试{target_label}{action}连接…")
        self._test_thread = _TestThread(
            Translator(self.db),
            mode=mode,
            base_url=base_url,
            api_key=api_key,
            model=model,
            api_format=api_format,
            is_local=is_local,
            target_label=target_label,
            parent=self,
        )
        self._test_thread.finished_result.connect(self._test_finished)
        self._test_thread.start()

    def _test_finished(self, ok: bool, message: str) -> None:
        self.test_button.setEnabled(True)
        self.test_polish_button.setEnabled(True)
        if ok:
            self._set_test_status(f"连接成功：{message[:120]}", error=False)
        else:
            self._set_test_status(f"连接失败：{message[:220]}", error=True)
        self._test_thread = None

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(app_data_dir())))

    def _clear_data(self) -> None:
        confirmed = ConfirmDialog.ask(
            self,
            "清空生词本",
            "这会删除所有词条、遇见记录和复习记录，设置不会被删除。\n\n确定继续吗？",
            confirm_text="清空",
            cancel_text="保留",
            danger=True,
        )
        if not confirmed:
            return
        self.db.clear()
        self.data_cleared.emit()
        InfoDialog.show_message(self, "已清空", "生词本已经清空，可以重新开始收集。")
