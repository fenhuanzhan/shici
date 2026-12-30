"""Regression coverage for cloud polish routing, error hints and selection context."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_polish_routing_")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from app.controller import AppController
from core.database import Database
from core.selection import (
    CapturedSelection,
    _ClipboardSnapshot,
    _trim_word_context_edge,
)
from core.translator import PolishResult, Translator
from ui import theme
from ui.floating import TranslationPopup
from ui.settings import SettingsPage


class _Stub:
    def __init__(self, db: Database, translator: Translator):
        self.db = db
        self.translator = translator
        self.popup = type("P", (), {"clear_polish_session_cache": lambda self: None})()
        self.synced = 0
        self.toasts: list[tuple] = []
        self.window = type(
            "W",
            (),
            {"settings": type("S", (), {"load": lambda self: None})()},
        )()

    def _sync_provider_actions(self):
        self.synced += 1

    def _toast(self, *args):
        self.toasts.append(args)


def _configure_llms(db: Database) -> None:
    db.set_setting("local_base_url", "http://127.0.0.1:8081/v1")
    db.set_setting("local_model", "local-model")
    db.set_setting("openai_base_url", "https://cloud.example.test/v1")
    db.set_setting("openai_model", "cloud-model")
    db.set_setting("openai_api_key", "sk-cloud")
    db.set_setting("openai_format", "openai")


def main() -> int:
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())

    # --- Legacy DB migration: cloud provider + legacy local polish becomes auto once.
    tmp = tempfile.mkdtemp(prefix="shici_route_db_")
    path = Path(tmp) / "shici.db"
    db = Database(path)
    _configure_llms(db)
    db.set_setting("provider", "openai")
    db.set_setting("polish_provider", "local")
    db.conn.execute("DELETE FROM meta WHERE key = 'polish_follow_cloud_v1'")
    db.conn.commit()
    db.close()

    db = Database(path)
    assert db.get_setting("polish_provider") == "auto", db.get_setting("polish_provider")
    # A later explicit local pin is preserved across restarts.
    db.set_setting("polish_provider", "local")
    db.close()
    db = Database(path)
    assert db.get_setting("polish_provider") == "local", db.get_setting("polish_provider")

    translator = Translator(db)

    # Resolver: auto follows the active cloud provider; explicit pins win.
    db.set_setting("provider", "openai")
    db.set_setting("polish_provider", "auto")
    url, key, model, is_local, fmt = translator._resolve_llm_target("polish")
    assert (url, key, model, is_local, fmt) == (
        "https://cloud.example.test/v1", "sk-cloud", "cloud-model", False, "openai"
    ), (url, key, model, is_local, fmt)
    db.set_setting("polish_provider", "local")
    assert translator._resolve_llm_target("polish")[3] is True
    db.set_setting("polish_provider", "cloud")
    db.set_setting("provider", "local")
    assert translator._resolve_llm_target("polish")[3] is False

    # Explicit local pin survives switching the translation source to cloud.
    db.set_setting("provider", "local")
    db.set_setting("polish_provider", "local")
    stub = _Stub(db, translator)
    AppController.set_translation_provider(stub, "openai", show_feedback=False)
    assert db.get_setting("provider") == "openai"
    assert db.get_setting("polish_provider") == "local", db.get_setting("polish_provider")
    assert stub.synced == 1
    # Legacy implicit local normalizes to auto and then follows the active LLM.
    db.conn.execute("UPDATE settings SET value = 'local' WHERE key = 'polish_provider'")
    db.conn.execute("UPDATE settings SET value = '0' WHERE key = 'polish_provider_explicit'")
    db.conn.commit()
    assert translator.get_polish_target_info()["source"] == "auto"
    AppController.set_translation_provider(stub, "openai", show_feedback=False)
    assert db.get_setting("polish_provider") == "auto", db.get_setting("polish_provider")
    AppController.set_translation_provider(stub, "local", show_feedback=False)
    assert translator._resolve_llm_target("polish")[3] is True
    AppController.set_translation_provider(stub, "openai", show_feedback=False)
    assert translator._resolve_llm_target("polish")[3] is False
    # Switching translation back to local keeps an explicit cloud polish pin.
    db.set_setting("polish_provider", "cloud")
    AppController.set_translation_provider(stub, "local", show_feedback=False)
    assert db.get_setting("polish_provider") == "cloud"

    # Public polish() goes through the cloud target selected by routing.
    db.set_setting("provider", "openai")
    db.set_setting("polish_provider", "auto")
    captured: dict = {}

    def fake_polish(self, text, style_key, **kwargs):
        captured.update(kwargs)
        return PolishResult(text, "Polished.", style_key, "自然流畅", "cloud", "en")

    original = Translator._polish_with_config
    Translator._polish_with_config = fake_polish
    try:
        result = translator.polish("Some draft text.", "fluent")
    finally:
        Translator._polish_with_config = original
    assert result.polished == "Polished."
    assert captured["base_url"] == "https://cloud.example.test/v1"
    assert captured["model"] == "cloud-model"
    assert captured["is_local"] is False
    assert captured["api_format"] == "openai"

    # Settings: explicit local/cloud pins are kept when switching provider;
    # auto follows the selected translation source in both directions.
    page = SettingsPage(db)
    db.set_setting("provider", "local")
    db.set_setting("polish_provider", "local")
    page.load()
    assert page.polish_provider_combo.currentData() == "local"
    page._set_combo_data("openai", page.provider_combo)
    page._provider_changed()
    assert page.polish_provider_combo.currentData() == "local", page.polish_provider_combo.currentData()
    page._set_combo_data("auto", page.polish_provider_combo)
    page._polish_provider_changed()
    page._set_combo_data("openai", page.provider_combo)
    page._provider_changed()
    assert page.polish_provider_combo.currentData() == "auto"
    assert page._effective_polish_route("openai", "auto") == "cloud"
    assert page._effective_polish_route("local", "auto") == "local"
    page._set_combo_data("cloud", page.polish_provider_combo)
    page._polish_provider_changed()
    page._set_combo_data("local", page.provider_combo)
    page._provider_changed()
    assert page.polish_provider_combo.currentData() == "cloud", page.polish_provider_combo.currentData()
    # Legacy implicit local (marker says not explicitly pinned) displays as auto.
    db.conn.execute("UPDATE settings SET value = 'local' WHERE key = 'polish_provider'")
    db.conn.execute("UPDATE settings SET value = '0' WHERE key = 'polish_provider_explicit'")
    db.conn.commit()
    page.load()
    assert page.polish_provider_combo.currentData() == "auto", page.polish_provider_combo.currentData()
    page.close()

    # Popup context preview keeps the selected sentence and never starts mid-word.
    popup = TranslationPopup()
    sentence = "The two branches share a unified split-output acceptance check."
    context = (
        "Before this point the paper describes how to localize the nominal size and the two "
        "deviation fields with GeoRole-Net before decoding them separately and assembling the "
        "resulting string. "
        + sentence
        + " Afterwards the decoder renders the assembled sentence and compares both outputs."
    )
    popup._set_context(context, sentence)
    shown = popup.context_label.text()
    assert sentence in shown, shown
    assert "…" in shown and not shown.lstrip("…").startswith("oc"), shown

    # Translation error preview also centers the selected sentence.
    captured_sel = CapturedSelection(
        text=sentence,
        context=context,
        source_app="Word",
        source_title="manuscript.docx",
        kind="sentence",
    ) if "kind" in CapturedSelection.__dataclass_fields__ else CapturedSelection(
        text=sentence,
        context=context,
        source_app="Word",
        source_title="manuscript.docx",
    )
    popup.present_error(captured_sel, "无法连接本地模型服务（http://127.0.0.1:8081/v1），请先启动本地模型")
    shown = popup.context_label.text()
    assert sentence in shown, shown
    assert popup.context_box.isVisibleTo(popup)
    popup.close()

    # Word fixed-window context trimming drops only the half words at the range edges.
    assert _trim_word_context_edge("ocalize the nominal size", leading=True).strip() == "the nominal size"
    assert _trim_word_context_edge("size and the two", leading=False).strip() == "size and the"
    assert _trim_word_context_edge("连续中文没有空格", leading=True) == "连续中文没有空格"

    # Restoring an originally-empty clipboard clears text grabbed by Ctrl+C.
    clipboard = app.clipboard()
    clipboard.setText("grabbed selection")
    _ClipboardSnapshot([], None).restore(clipboard)
    assert clipboard.text() == "", repr(clipboard.text())

    db.close()
    print("POLISH_ROUTING_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
