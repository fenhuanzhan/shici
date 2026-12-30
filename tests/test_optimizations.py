"""Comprehensive verification for batch delete, smooth popup transitions, mouse hotkeys, and dual review modes."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_opt_")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from core.database import Database, iso
from core.hotkey import (
    GlobalHotkey,
    format_hotkey,
    is_valid_hotkey,
    normalize_hotkey,
    parse_hotkey,
    parse_mouse_hotkey,
)
from core.selection import CapturedSelection
from core.translator import TranslationResult
from ui import library as library_module
from ui import theme
from ui.dialog import InfoDialog
from ui.floating import TranslationPopup
from ui.mainwindow import MainWindow
from ui.particles import DissolveOverlay, ParticleBurst
from ui.settings import HotkeyEdit, SettingsPage


def test_batch_delete_via_button_click(app: QApplication) -> None:
    db_path = ROOT / "tests" / "artifacts" / "opt_batch.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    db = Database(db_path)
    for word in ("ephemeral", "ubiquitous", "resilient", "serendipity"):
        db.add_or_update_entry(word, f"释义 {word}", kind="word")

    window = MainWindow(db)
    window.show_page("library")
    window.show()
    app.processEvents()

    # Click the actual batch button (the old bug passed clicked(bool)=False and broke this)
    window.library.batch_button.click()
    app.processEvents()
    assert window.library._batch_mode is True, "batch button click did not enter batch mode"
    assert window.library.batch_bar.isVisible()

    # Click rows directly in batch mode
    rows = list(window.library._row_widgets.values())
    assert len(rows) == 4
    QTest.mouseClick(rows[0], Qt.MouseButton.LeftButton)
    QTest.mouseClick(rows[2], Qt.MouseButton.LeftButton)
    app.processEvents()
    assert len(window.library._batch_ids) == 2

    original_ask = library_module.ConfirmDialog.ask
    library_module.ConfirmDialog.ask = staticmethod(lambda *args, **kwargs: True)
    try:
        window.library.batch_delete.click()
    finally:
        library_module.ConfirmDialog.ask = original_ask
    app.processEvents()

    remaining = db.list_entries(limit=20)
    assert len(remaining) == 2, f"expected 2 remaining entries, got {len(remaining)}"
    assert window.library._batch_mode is False
    assert window.library.batch_bar.isHidden()

    # Also test select-all + delete remaining
    window.library.batch_button.click()
    app.processEvents()
    window.library.batch_select_all.click()
    app.processEvents()
    assert len(window.library._batch_ids) == 2
    library_module.ConfirmDialog.ask = staticmethod(lambda *args, **kwargs: True)
    try:
        window.library.batch_delete.click()
    finally:
        library_module.ConfirmDialog.ask = original_ask
    app.processEvents()
    assert len(db.list_entries(limit=20)) == 0

    window._quitting = True
    window.close()
    db.close()
    print("OPT_BATCH_DELETE_OK")


def test_translation_popup_smooth_transition(app: QApplication) -> None:
    popup = TranslationPopup()
    captured = CapturedSelection(
        text="serendipity",
        context="Finding something valuable when you are looking for something else.",
        source_app="Test Reader",
        source_title="paper.pdf",
        method="clipboard",
    )
    popup.present_loading(captured)
    app.processEvents()
    assert popup.isVisible()
    first_pos = popup.pos()

    result = TranslationResult(
        source="serendipity",
        translation="意外发现珍奇事物的运气；机缘巧合\n" * 4,
        provider="youdao",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˌserənˈdɪpəti",
    )
    popup.present_result(captured, result)
    app.processEvents()

    # Must not reset opacity to 0 during loading -> result morph
    assert popup.windowOpacity() > 0.9, f"unexpected opacity flash: {popup.windowOpacity()}"
    # Horizontal anchor must remain stable (no jump to cursor)
    assert popup.x() == first_pos.x(), f"popup x jumped from {first_pos.x()} to {popup.x()}"
    assert popup.y() <= first_pos.y()
    assert not popup._passive

    # Trigger mark_saved while geometry morph animation is running; burst must wait
    # until geometry settles and align with save_button without clipping.
    entry = {"id": 1, "text": "serendipity"}
    popup.mark_saved(entry, True, 1)
    assert not popup.findChildren(ParticleBurst), "burst fired before morph animation completed"
    QTest.qWait(240)
    app.processEvents()
    bursts = popup.findChildren(ParticleBurst)
    assert bursts, "expected ParticleBurst after morph animation finished"
    pb = bursts[-1]
    assert pb.rect() == popup.rect()
    btn_center = popup.save_button.mapTo(popup, popup.save_button.rect().center())
    assert abs(pb._center.x() - btn_center.x()) <= 2.0
    assert abs(pb._center.y() - btn_center.y()) <= 2.0

    popup.dismiss(animated=False)
    app.processEvents()
    assert not popup.isVisible()
    print("OPT_POPUP_TRANSITION_OK")


def test_popup_pin_and_outside_dismiss(app: QApplication) -> None:
    from PySide6.QtCore import QPoint

    popup = TranslationPopup()
    captured = CapturedSelection(
        text="resilience",
        context="Context sentence.",
        source_app="Test Reader",
        source_title="doc.pdf",
        method="clipboard",
    )
    result = TranslationResult(
        source="resilience",
        translation="韧性；恢复力",
        provider="youdao",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
    )
    popup.present_result(captured, result)
    app.processEvents()
    assert popup.isVisible()
    assert popup._outside_timer.isActive()

    # Clicking inside popup must NOT dismiss
    inside = popup.frameGeometry().center()
    assert popup._handle_outside_click(inside) is False
    assert popup.isVisible()

    # Enabling pin stops outside watch and ignores outside clicks
    popup.pin_button.click()
    app.processEvents()
    assert popup._pinned is True
    assert not popup._outside_timer.isActive()
    outside = QPoint(popup.frameGeometry().right() + 60, popup.frameGeometry().bottom() + 60)
    assert popup._handle_outside_click(outside) is False
    assert popup.isVisible()

    # Unpinning resumes outside watch and clicking outside dismisses cleanly
    popup.pin_button.click()
    app.processEvents()
    assert popup._pinned is False
    assert popup._outside_timer.isActive()
    assert popup._handle_outside_click(outside) is True
    QTest.qWait(150)
    app.processEvents()
    assert not popup.isVisible()

    # Closing while pinned must reset pin state for the next popup
    popup.present_result(captured, result)
    app.processEvents()
    popup.pin_button.click()
    app.processEvents()
    assert popup._pinned is True
    popup.dismiss(animated=False)
    app.processEvents()
    assert popup._pinned is False
    assert popup.pin_button.isChecked() is False
    print("OPT_POPUP_PIN_DISMISS_OK")


def test_auto_select_default_and_migration(app: QApplication) -> None:
    import sqlite3

    db_path = ROOT / "tests" / "artifacts" / "opt_autoselect.db"
    if db_path.exists():
        db_path.unlink()

    # Fresh database must default auto_select to False
    fresh_db = Database(db_path)
    assert fresh_db.get_bool("auto_select", True) is False
    fresh_db.close()

    # Legacy database with auto_select='1' and no migration flag gets migrated once
    if db_path.exists():
        db_path.unlink()
    db_legacy = Database(db_path)
    db_legacy.set_setting("auto_select", True)
    db_legacy.conn.execute("DELETE FROM meta WHERE key = 'auto_select_default_off_v1'")
    db_legacy.conn.commit()
    db_legacy.close()

    migrated_db = Database(db_path)
    assert migrated_db.get_bool("auto_select", True) is False
    # If the user explicitly turns auto_select back on, subsequent opens preserve it
    migrated_db.set_setting("auto_select", True)
    migrated_db.close()

    reopened_db = Database(db_path)
    assert reopened_db.get_bool("auto_select", False) is True
    reopened_db.close()
    print("OPT_AUTO_SELECT_OK")


def test_mouse_hotkeys(app: QApplication) -> None:
    assert parse_mouse_hotkey("MouseX1") == (0, "MouseX1")
    assert parse_mouse_hotkey("Alt+MouseRight") == (0x0001, "MouseRight")
    assert parse_mouse_hotkey("鼠标中键") == (0, "MouseMiddle")
    assert parse_mouse_hotkey("MouseLeft") is None  # bare left click must be rejected
    assert parse_mouse_hotkey("MouseRight") is None  # bare right click must be rejected
    assert is_valid_hotkey("MouseX2")
    assert is_valid_hotkey("Alt+Q")
    assert parse_hotkey("MouseX1") is None
    assert normalize_hotkey("alt + 鼠标侧键1") == "Alt+MouseX1"
    assert format_hotkey("Alt+MouseX1") == "Alt+鼠标侧键1"
    assert format_hotkey("Alt+MouseX1", spaced=True) == "Alt + 鼠标侧键1"

    edit = HotkeyEdit()
    edit.show()
    app.processEvents()
    edit.setFocus()
    app.processEvents()

    # Simulate middle mouse button press while capturing
    pos = QPointF(edit.rect().center())
    gpos = QPointF(edit.mapToGlobal(edit.rect().center()))
    mid_ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        pos,
        gpos,
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.MiddleButton,
        Qt.KeyboardModifier.NoModifier,
    )
    edit.mousePressEvent(mid_ev)
    app.processEvents()
    assert edit.sequence() == "MouseMiddle", edit.sequence()
    assert edit.text() == "鼠标中键", edit.text()

    # Simulate Alt+Right click while capturing
    edit.setFocus()
    app.processEvents()
    alt_right = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        pos,
        gpos,
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.AltModifier,
    )
    edit.mousePressEvent(alt_right)
    app.processEvents()
    assert edit.sequence() == "Alt+MouseRight", edit.sequence()
    assert edit.text() == "Alt+鼠标右键", edit.text()

    # Settings save + GlobalHotkey mouse registration & switch
    db = Database(ROOT / "tests" / "artifacts" / "opt_hotkey.db")
    db.clear()
    settings = SettingsPage(db)
    settings.load()
    settings.hotkey_edit.set_sequence("MouseX1")
    settings.ocr_hotkey_edit.set_sequence("Alt+MouseRight")
    assert settings.save(show_message=False) is True
    assert db.get_setting("hotkey") == "MouseX1"
    assert db.get_setting("ocr_hotkey") == "Alt+MouseRight"

    # Duplicate check between keyboard/mouse normalized aliases
    warnings: list[str] = []
    orig = InfoDialog.show_message
    InfoDialog.show_message = lambda parent, title, text: warnings.append(text)  # type: ignore[assignment]
    try:
        settings.ocr_hotkey_edit.set_sequence("MouseX1")
        assert settings.save(show_message=False) is False
    finally:
        InfoDialog.show_message = orig  # type: ignore[assignment]
    assert warnings and "不同的快捷键" in warnings[-1]

    hk1 = GlobalHotkey("MouseX1")
    hk2 = GlobalHotkey("MouseX1")
    try:
        assert hk1.registered is True
        assert hk2.registered is False  # same mouse binding must conflict cleanly
        assert hk1.set_sequence("Alt+F9") is True
        hk1.suspend()
        assert hk1.registered is False
        assert hk1.resume() is True
    finally:
        hk1.close()
        hk2.close()
    settings.close()
    db.close()
    print("OPT_MOUSE_HOTKEY_OK")


def test_dual_review_modes(app: QApplication) -> None:
    controller = AppController(app)
    now = datetime.now(timezone.utc)
    for word in ("ablation", "heuristic", "stochastic"):
        entry, _, _ = controller.db.add_or_update_entry(
            word,
            f"释义 {word}",
            kind="word",
            context=f"Context for {word}.",
            source_app="Test",
            source_title="doc.pdf",
        )
        controller.db.conn.execute(
            "UPDATE entries SET due_at = ? WHERE id = ?",
            (iso(now - timedelta(hours=2)), int(entry["id"])),
        )
    controller.db.conn.commit()
    controller.db.set_setting("review_auto_rain", False)
    controller.apply_settings(controller.db.all_settings())
    assert not controller._review_timer.isActive(), "timer should stay off when review_auto_rain=False"

    controller.start()
    app.processEvents()

    # 1) Floating rain mode
    controller.start_review_session()
    app.processEvents()
    assert controller.review_rain.count() == 3
    assert controller.window.review.stop_rain_button.isVisibleTo(controller.window.review)

    # Clicking Dashboard's "界面复习" must stop floating rain and launch in-UI card review
    controller.window.dashboard.review_button.click()
    app.processEvents()
    assert controller.review_rain.count() == 0, "floating rain should stop when starting UI review"
    assert controller.window.stack.currentIndex() == 2  # review page
    assert controller.window.review.stack.currentIndex() == 1  # active card mode

    # Test Space reveal + 1/2/3 keyboard rating in UI review mode
    for key in (Qt.Key.Key_3, Qt.Key.Key_2, Qt.Key.Key_1):
        assert controller.window.review.answer_box.isHidden()
        QTest.keyClick(controller.window.review, Qt.Key.Key_Space)
        app.processEvents()
        assert not controller.window.review.answer_box.isHidden()
        QTest.keyClick(controller.window.review, key)
        app.processEvents()

    assert controller.window.review.stack.currentIndex() == 2  # done page
    assert "认识 1" in controller.window.review.done_text.text()

    # Switching away and back to "review" must reset done page back to idle (not get stuck!)
    controller.window.show_page("today")
    app.processEvents()
    controller.window.show_page("review")
    app.processEvents()
    assert controller.window.review.stack.currentIndex() == 0

    controller.quit()
    app.processEvents()
    controller.shutdown()
    print("OPT_DUAL_REVIEW_OK")


def test_floating_rain_corners_close_and_effects(app: QApplication) -> None:
    from PySide6.QtGui import QGuiApplication

    controller = AppController(app)
    now = datetime.now(timezone.utc)
    ids: list[int] = []
    for word in ("epistemology", "heuristic", "stochastic", "parsimony"):
        entry, _, _ = controller.db.add_or_update_entry(
            word,
            f"释义 {word}",
            kind="word",
            context=f"Context for {word}.",
            source_app="Test",
            source_title="paper.pdf",
        )
        ids.append(int(entry["id"]))
        controller.db.conn.execute(
            "UPDATE entries SET due_at = ? WHERE id = ?",
            (iso(now - timedelta(hours=2)), int(entry["id"])),
        )
    controller.db.conn.commit()
    controller.db.set_setting("review_auto_rain", True)
    controller.db.set_setting("review_batch_size", 5)

    # 1) Start with due entries -> forgetting-curve timer arms automatically (~8s)
    controller.start()
    app.processEvents()
    assert controller._review_timer.isActive()
    assert controller._review_timer.interval() <= 9000

    # 2) Auto-launch caps cleanly at <= 3 corner bubbles
    controller._launch_floating_rain(auto=True)
    QTest.qWait(450)
    app.processEvents()
    assert controller.review_rain.count() == 3, controller.review_rain.count()

    # Verify bubbles stay in edge/corner zones (away from center 36% of screen)
    screen = QGuiApplication.primaryScreen()
    geo = screen.availableGeometry()
    center_box = geo.adjusted(
        int(geo.width() * 0.32),
        int(geo.height() * 0.32),
        -int(geo.width() * 0.32),
        -int(geo.height() * 0.32),
    )
    bubbles = list(controller.review_rain._bubbles.items())
    for _, b in bubbles:
        assert not b.frameGeometry().intersects(center_box), (
            f"bubble {b.frameGeometry()} intruded into center {center_box}"
        )

    # 3) Click a bubble -> ReviewPopup opens without overlapping bubble, and close_button works
    first_id, first_bubble = bubbles[0]
    QTest.mouseClick(first_bubble, Qt.MouseButton.LeftButton)
    QTest.qWait(260)
    app.processEvents()
    assert controller.review_popup.isVisible()
    assert not controller.review_popup.frameGeometry().intersects(first_bubble.frameGeometry()), (
        "popup overlaps bubble and could block close button"
    )
    QTest.mouseClick(controller.review_popup.close_button, Qt.MouseButton.LeftButton)
    QTest.qWait(60)
    app.processEvents()
    assert not controller.review_popup.isVisible(), "ReviewPopup close_button did not dismiss"

    # 4) Distinct pixel-level DissolveOverlay effects for know / fuzzy / forgot
    for (eid, bubble), rating in zip(bubbles, ("know", "fuzzy", "forgot")):
        QTest.mouseClick(bubble, Qt.MouseButton.LeftButton)
        QTest.qWait(220)
        app.processEvents()
        assert controller.review_popup.isVisible()
        btn = {
            "know": controller.review_popup.know_button,
            "fuzzy": controller.review_popup.fuzzy_button,
            "forgot": controller.review_popup.forgot_button,
        }[rating]
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
        app.processEvents()
        assert bubble.card.property("rating") == rating
        assert not controller.review_popup.isVisible()
        overlays = [ov for ov in DissolveOverlay._active_overlays if ov._rating == rating]
        assert len(overlays) >= 1, f"expected DissolveOverlay for {rating}"
        QTest.qWait(220)
        app.processEvents()
        if rating == "know":
            assert len(overlays[0]._erode_cells) >= 80
            assert overlays[0]._erode_cursor > 0
            assert len(overlays[0]._dust) > 0
        elif rating == "fuzzy":
            assert len(overlays[0]._mist_puffs) >= 50
        else:
            assert overlays[0]._shatter_broken is True
            assert len(overlays[0]._shards) >= 16

    QTest.qWait(1450)
    app.processEvents()
    assert not DissolveOverlay._active_overlays, "DissolveOverlay should auto-cleanup after finishing"
    assert controller.review_rain.count() == 0

    # 4b) Right-clicking a bubble dismisses it immediately ("右键收起")
    controller.start_review_session()
    QTest.qWait(350)
    app.processEvents()
    initial_rain = controller.review_rain.count()
    assert initial_rain >= 1
    right_target = next(iter(controller.review_rain._bubbles.values()))
    QTest.mouseClick(right_target, Qt.MouseButton.RightButton)
    QTest.qWait(220)
    app.processEvents()
    assert controller.review_rain.count() == initial_rain - 1, "right-click did not dismiss bubble"
    controller.stop_floating_review()
    app.processEvents()

    # 5) Future-due word schedules closer to its forgetting-curve due_at (e.g. ~10 min, not 30 min)
    controller.db.clear()
    future_entry, _, _ = controller.db.add_or_update_entry("laconic", "简练的", kind="word")
    controller.db.conn.execute(
        "UPDATE entries SET due_at = ? WHERE id = ?",
        (iso(datetime.now(timezone.utc) + timedelta(minutes=8)), int(future_entry["id"])),
    )
    controller.db.conn.commit()
    controller._last_rain_finished_at = 0.0
    controller._schedule_next_auto_rain(initial=False)
    assert controller._review_timer.isActive()
    assert 6 * 60 * 1000 <= controller._review_timer.interval() <= 9 * 60 * 1000, (
        controller._review_timer.interval()
    )

    controller.quit()
    app.processEvents()
    controller.shutdown()
    print("OPT_FLOATING_CORNER_EFFECTS_OK")


def test_autostart_registry(app: QApplication) -> None:
    from core.autostart import is_autostart_enabled, set_autostart, startup_command

    test_key = "Shici_UnitTest"
    try:
        assert "--startup" in startup_command()
        ok, err = set_autostart(True, value_name=test_key)
        assert ok is True, err
        assert is_autostart_enabled(test_key) is True
        ok, err = set_autostart(False, value_name=test_key)
        assert ok is True, err
        assert is_autostart_enabled(test_key) is False
    finally:
        set_autostart(False, value_name=test_key)

    db = Database(ROOT / "tests" / "artifacts" / "opt_autostart.db")
    db.clear()
    page = SettingsPage(db)
    page.load()
    assert page.auto_start_switch.isChecked() == is_autostart_enabled()
    page.auto_start_switch.setChecked(True)
    collected = page._collect()
    assert collected["auto_start"] is True
    page.close()
    db.close()
    print("OPT_AUTOSTART_OK")


def test_local_api_polish_and_ctrl_hygiene(app: QApplication) -> None:
    import ctypes
    from unittest.mock import patch
    from core.selection import _send_ctrl_c
    from core.translator import PolishResult, Translator

    # 1) _send_ctrl_c must use SendInput and leave Ctrl completely unlatched
    sent_batches: list[list[tuple[int, int, int]]] = []

    def fake_send_inputs(*events):
        sent_batches.append(
            [(int(ev.union.ki.wVk), int(ev.union.ki.wScan), int(ev.union.ki.dwFlags)) for ev in events]
        )

    with patch("core.selection._send_inputs", side_effect=fake_send_inputs):
        with patch("core.selection._is_down", return_value=False):
            _send_ctrl_c()
    assert len(sent_batches) >= 2
    assert any(flags == 0 and vk == 0xA2 for batch in sent_batches for vk, _, flags in batch)
    assert any((flags & 0x0002) and vk == 0xA2 for batch in sent_batches for vk, _, flags in batch)
    assert not (ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000)

    # 2) SettingsPage local provider (no API key needed) & 3-hotkey validation
    db = Database(ROOT / "tests" / "artifacts" / "opt_local_polish.db")
    db.clear()
    page = SettingsPage(db)
    page.load()
    page._set_combo_data("local")
    page._provider_changed()
    assert page.provider_stack.currentIndex() == 1
    assert page.local_base_edit.text().strip() == "http://127.0.0.1:8081/v1"
    assert "gemma-4" in page.local_model_edit.text().lower()
    assert page.local_key_edit.text() == ""
    assert page.save(show_message=False) is True
    assert db.get_setting("provider") == "local"
    assert db.get_setting("polish_hotkey") == "Alt+E"

    # Duplicate between polish_hotkey and hotkey must be rejected
    warnings: list[str] = []
    orig = InfoDialog.show_message
    InfoDialog.show_message = lambda parent, title, text: warnings.append(text)  # type: ignore[assignment]
    try:
        page.polish_hotkey_edit.set_sequence("Alt+Q")
        assert page.save(show_message=False) is False
    finally:
        InfoDialog.show_message = orig  # type: ignore[assignment]
    assert warnings and "不同的快捷键" in warnings[-1]
    page.polish_hotkey_edit.set_sequence("Alt+E")
    assert page.save(show_message=False) is True
    page.close()

    # 3) Deterministic local LLM + polish HTTP contract test (plus optional live check)
    translator = Translator(db)

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload
            self.text = ""
            self.headers = {"Content-Type": "application/json"}

        def json(self):
            return self._payload

        def close(self):
            return None

    captured_calls: list[dict] = []

    def fake_post(url, headers=None, json=None, proxies=None, stream=False, timeout=None):
        captured_calls.append({"url": url, "headers": headers, "json": json, "proxies": proxies})
        sys_msg = json["messages"][0]["content"]
        if "native English writing editor" in sys_msg or "STRICT ENGLISH REWRITE TASK" in sys_msg:
            if "academic" in sys_msg.lower() or "scholarly" in sys_msg.lower():
                content = "This study demonstrates superior performance across benchmarks."
            else:
                content = "This paper clearly shows our method performs better."
        elif "润色" in sys_msg:
            content = "这是润色后的流畅中文表达。"
        else:
            content = "n. 机缘巧合；意外发现珍奇事物的运气"
        return _FakeResp(
            200,
            {
                "model": "ggml-org/gemma-4-E2B-it-GGUF:Q4_0",
                "choices": [{"message": {"content": content}}],
            },
        )

    def fake_get(url, headers=None, proxies=None, timeout=None):
        return _FakeResp(200, {"data": [{"id": "ggml-org/gemma-4-E2B-it-GGUF:Q4_0"}]})

    with patch.object(translator.session, "get", side_effect=fake_get):
        detected = translator.list_local_models()
        assert detected == ["ggml-org/gemma-4-E2B-it-GGUF:Q4_0"]

    with patch.object(translator.session, "post", side_effect=fake_post):
        t_res = translator.translate("serendipity")
        assert "机缘巧合" in t_res.translation
        assert t_res.phonetic  # enriched from offline dictionary!
        assert captured_calls[-1]["url"] == "http://127.0.0.1:8081/v1/chat/completions"
        assert "Authorization" not in (captured_calls[-1]["headers"] or {})
        assert captured_calls[-1]["proxies"] == {"http": None, "https": None}
        assert captured_calls[-1]["json"]["chat_template_kwargs"] == {"enable_thinking": False}

        p_res = translator.polish("This paper basically shows our way is better.", style="academic")
        assert p_res.polished == "This study demonstrates superior performance across benchmarks."
        assert p_res.style == "academic"
        assert "NEVER translate to Chinese" in captured_calls[-1]["json"]["messages"][0]["content"]

        # Chinese input must stay Chinese
        p_zh = translator.polish("这个句子有点啰嗦需要改一下。", style="fluent")
        assert "中文" in p_zh.polished

    # Guard retries cleanly if a model still replies in Chinese for English input
    retry_attempts: list[str] = []

    def fake_post_chinese_once(url, headers=None, json=None, proxies=None, stream=False, timeout=None):
        retry_attempts.append(json["messages"][0]["content"])
        if len(retry_attempts) == 1:
            msg = "这是一个误翻译成中文的响应，不应该直接返回给英文润色。"
        else:
            msg = "Experiments yielded automated data while physical flow remained manual."
        return _FakeResp(
            200,
            {"model": "ggml-org/gemma-4-E2B-it-GGUF:Q4_0", "choices": [{"message": {"content": msg}}]},
        )

    with patch.object(translator.session, "post", side_effect=fake_post_chinese_once):
        guarded = translator.polish(
            "experiments providing automated data while flow to physical setup was manual.",
            style="concise",
        )
        assert len(retry_attempts) == 2
        assert "Experiments yielded automated data" in guarded.polished
        assert translator.get_cached_polish(
            "experiments providing automated data while flow to physical setup was manual.",
            style="concise",
        ) is not None

    # SSE streaming contract check
    class _FakeSSEResp:
        status_code = 200
        headers = {"Content-Type": "text/event-stream"}

        def iter_lines(self, decode_unicode=True):
            for chunk in (
                'data: {"choices":[{"delta":{"content":"Experiments yield "}}]}',
                'data: {"choices":[{"delta":{"content":"automated data cleanly."}}]}',
                "data: [DONE]",
            ):
                yield chunk

        def close(self):
            return None

    streamed_parts: list[str] = []
    with patch.object(translator.session, "post", return_value=_FakeSSEResp()):
        stream_res = translator.polish(
            "Experiments make data automatic cleanly.",
            style="formal",
            on_chunk=streamed_parts.append,
        )
        assert streamed_parts and streamed_parts[-1] == "Experiments yield automated data cleanly."
        assert stream_res.polished == "Experiments yield automated data cleanly."

    print("OPT_LOCAL_LLM_CONTRACT_OK", flush=True)

    # 4) TranslationPopup density typography, polish style chip switch & copy burst
    popup = TranslationPopup()
    short_cap = CapturedSelection(text="serendipity", source_app="Edge", method="clipboard")
    popup.present_loading(short_cap)
    assert popup.source_label.property("density") == "word"

    captured = CapturedSelection(
        text="This paper basically tries to show our approach works well across multiple real-world evaluations.",
        context="Academic writing draft.",
        source_app="Word",
        source_title="draft.docx",
        method="clipboard",
        editable=False,
        edit_reason="「Microsoft Edge」当前处于网页或只读阅读视图，无法直接输入",
    )
    switched_styles: list[str] = []
    popup.polish_requested.connect(lambda st: switched_styles.append(st))
    popup.present_polish_loading(captured, "fluent")
    app.processEvents()
    assert popup.source_label.property("density") == "sentence"
    assert popup.style_bar.isVisible()
    polish_res = PolishResult(
        source=captured.text,
        polished="This paper demonstrates the effectiveness of our proposed approach.",
        style="fluent",
        style_label="自然流畅",
        provider="gemma-4-E2B-it-GGUF",
        language="en",
    )
    popup.present_polished(captured, polish_res)
    app.processEvents()
    pos_before = popup.pos()
    assert popup.diff_toggle_chip.isChecked() is True
    assert popup.translation_label.textFormat() == Qt.TextFormat.RichText
    assert "<span" in popup.translation_label.text()
    assert "effectiveness" in popup.translation_label.text()
    assert popup.translation_label.property("density") == "sentence"
    assert popup.save_button.text() == "复制结果"
    assert popup.replace_button.isVisible() and popup.replace_button.isEnabled()

    # Clicking "学术书面" chip must emit polish_requested("academic"), stay visible & fixed in place
    # without attaching QGraphicsOpacityEffect or collapsing height.
    height_before = popup.height()
    QTest.mouseClick(popup._style_buttons["academic"], Qt.MouseButton.LeftButton)
    app.processEvents()
    assert switched_styles == ["academic"]
    assert popup.isVisible() and popup.pos() == pos_before
    popup.present_polish_loading(captured, "academic", keep_position=True)
    app.processEvents()
    assert popup.kind_pill.text() == "学术书面"
    assert popup.height() >= height_before
    assert popup.body_widget.graphicsEffect() is None
    assert popup.translation_label.graphicsEffect() is None

    # Streaming delta updates text smoothly at full opacity
    popup.present_polish_delta("This study demonstrates superior ")
    app.processEvents()
    assert popup.translation_label.property("loading") == "false"
    assert "This study demonstrates superior" in popup.translation_label.text()

    popup.present_polished(
        captured,
        PolishResult(
            source=captured.text,
            polished="This study demonstrates the efficacy of our proposed framework.",
            style="academic",
            style_label="学术书面",
            provider="gemma-4-E2B-it-GGUF",
            language="en",
        ),
        instant_switch=True,
    )
    app.processEvents()
    assert popup.kind_pill.text() == "学术书面"
    assert popup.body_widget.graphicsEffect() is None
    assert "已缓存" in popup.status_label.text()

    # Instant synchronous cache switch on controller
    cached_cap = CapturedSelection(
        text="Experiments make data automatic cleanly.",
        source_app="记事本",
        method="clipboard",
        editable=True,
    )
    controller_cached = AppController(app)
    with patch.object(controller_cached.translator, "get_cached_polish", return_value=polish_res):
        controller_cached._on_popup_polish_requested.__self__  # verify callable exists
        controller_cached._current_captured = cached_cap
        controller_cached._on_popup_polish_requested("fluent")
        assert controller_cached.popup.isVisible()
        assert controller_cached._current_polish_result is polish_res
    controller_cached.quit()
    app.processEvents()
    controller_cached.shutdown()

    popup.save_button.click()
    app.processEvents()
    assert QApplication.clipboard().text() == "This study demonstrates the efficacy of our proposed framework."
    assert popup.save_button.text() == "已复制"
    assert db.stats()["total"] == 0, "polishing must not pollute vocabulary notebook"
    popup.dismiss(animated=False)
    app.processEvents()

    # 5) Replace-original modal alert on non-editable window & direct replace on editable window
    from app import controller as controller_module

    controller = AppController(app)
    assert controller.hotkey.registered
    assert controller.polish_hotkey.registered
    assert controller.ocr_hotkey.registered
    assert format_hotkey(controller.polish_hotkey.sequence, spaced=True) in controller.window.sidebar.shortcut_caps.text()

    alerts: list[tuple[str, str]] = []
    orig_info = controller_module.InfoDialog.show_message
    controller_module.InfoDialog.show_message = lambda parent, title, msg: alerts.append((title, msg))  # type: ignore[assignment]
    try:
        ro_cap = CapturedSelection(
            text="sample sentence",
            source_app="Microsoft Edge",
            hwnd=12345,
            method="clipboard",
            editable=False,
            edit_reason="「Microsoft Edge」当前处于网页或只读阅读视图，无法直接输入",
        )
        ro_res = PolishResult(
            source="sample sentence",
            polished="refined sample sentence",
            style="fluent",
            style_label="自然流畅",
            provider="local",
            language="en",
        )
        controller._current_captured = ro_cap
        controller._current_polish_result = ro_res
        controller.popup.present_polished(ro_cap, ro_res)
        app.processEvents()
        controller.replace_current_polish()
        assert alerts and alerts[-1][0] == "当前位置不可输入"
        assert "Microsoft Edge" in alerts[-1][1]
        controller.popup.dismiss(animated=False)

        # Editable selection routes to replace_selection cleanly
        ed_cap = CapturedSelection(
            text="sample draft",
            source_app="记事本",
            hwnd=67890,
            method="clipboard",
            editable=True,
        )
        controller._current_captured = ed_cap
        controller._current_polish_result = ro_res
        controller.popup.present_polished(ed_cap, ro_res)
        app.processEvents()
        with patch("app.controller.replace_selection", return_value=(True, "")) as mock_replace:
            controller.replace_current_polish()
            mock_replace.assert_called_once_with(ed_cap, "refined sample sentence")
            assert not controller.popup.isVisible()
    finally:
        controller_module.InfoDialog.show_message = orig_info  # type: ignore[assignment]

    controller.quit()
    app.processEvents()
    controller.shutdown()
    db.close()
    print("OPT_LOCAL_POLISH_CTRL_OK")


def test_cache_layout_cloud_formats_and_local_dict(app: QApplication) -> None:
    import time
    from unittest.mock import patch
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from app.controller import AppController
    from core.selection import CapturedSelection
    from core.translator import CLOUD_API_PRESETS, POLISH_STYLES, Translator

    # 1) Default provider prioritizes local offline dictionary before any network request
    db = Database(ROOT / "tests" / "artifacts" / "opt_step4.db")
    db.clear()
    db.set_setting("provider", "mymemory")
    db.set_setting("offline_dict", True)
    translator = Translator(db)
    with patch.object(translator, "_youdao_word", side_effect=AssertionError("should hit local dict first")):
        with patch.object(translator, "_mymemory", side_effect=AssertionError("should hit local dict first")):
            word_res = translator.translate("example")
    assert "本地" in word_res.note or "离线词典" in word_res.provider
    assert word_res.translation.strip()
    print("OPT_LOCAL_DICT_FIRST_OK", flush=True)

    # 2) Cloud presets + OpenAI / Anthropic / Gemini formats & independent polish source
    page = SettingsPage(db)
    page.load()
    for preset_key, (_, expected_fmt, expected_url, expected_model) in CLOUD_API_PRESETS.items():
        if preset_key == "custom":
            continue
        idx = page.cloud_preset_combo.findData(preset_key)
        assert idx >= 0
        page.cloud_preset_combo.setCurrentIndex(idx)
        page._cloud_preset_selected()
        assert page.openai_format_combo.currentData() == expected_fmt
        assert page.base_edit.text() == expected_url
        assert page.model_edit.text() == expected_model

    # Keep translation on default local dictionary while routing polish to Cloud API
    page._set_combo_data("mymemory", page.provider_combo)
    page._set_combo_data("cloud", page.polish_provider_combo)
    page._provider_changed()
    page._polish_provider_changed()
    assert page.llm_stack.currentIndex() == 1
    assert page.llm_cloud_tab.isChecked() is True
    assert not page.openai_key_edit.isHidden()
    page._set_combo_data("anthropic", page.cloud_preset_combo)
    page._cloud_preset_selected()
    page.openai_key_edit.setText("sk-ant-test-key")
    assert page.save(show_message=False) is True
    page.close()

    class _MockResp:
        def __init__(self, status_code: int, payload: dict, headers: dict | None = None, sse_lines=None):
            self.status_code = status_code
            self._payload = payload
            self.headers = headers or {"Content-Type": "application/json"}
            self._sse_lines = sse_lines
            self.text = ""

        def json(self):
            return self._payload

        def iter_lines(self, decode_unicode=True):
            for line in self._sse_lines or ():
                yield line

        def close(self):
            return None

    recorded_cloud: list[dict] = []

    def fake_cloud_post(url, headers=None, json=None, proxies=None, stream=False, timeout=None):
        recorded_cloud.append({"url": url, "headers": headers or {}, "json": json or {}})
        if "anthropic" in url or "/messages" in url:
            if stream:
                return _MockResp(
                    200,
                    {},
                    headers={"Content-Type": "text/event-stream"},
                    sse_lines=[
                        'data: {"type":"message_start","message":{"model":"claude-sonnet-4-20250514"}}',
                        'data: {"type":"content_block_delta","delta":{"text":"Claude polished stream cleanly."}}',
                        "data: [DONE]",
                    ],
                )
            return _MockResp(
                200,
                {"model": "claude-sonnet-4-20250514", "content": [{"type": "text", "text": "Claude polished cleanly."}]},
            )
        return _MockResp(
            200,
            {
                "modelVersion": "gemini-2.5-flash",
                "candidates": [{"content": {"parts": [{"text": "Gemini polished cleanly."}]}}],
            },
        )

    with patch.object(translator.session, "post", side_effect=fake_cloud_post):
        ant_chunks: list[str] = []
        ant_res = translator.polish("Make this sentence smoother cleanly.", style="fluent", on_chunk=ant_chunks.append)
        assert ant_res.polished == "Claude polished stream cleanly."
        assert recorded_cloud[-1]["url"] == "https://api.anthropic.com/v1/messages"
        assert recorded_cloud[-1]["headers"].get("x-api-key") == "sk-ant-test-key"
        assert recorded_cloud[-1]["headers"].get("anthropic-version") == "2023-06-01"
        assert "messages" in recorded_cloud[-1]["json"] and "system" in recorded_cloud[-1]["json"]

        # Gemini native format
        db.set_setting("openai_format", "gemini")
        db.set_setting("openai_base_url", "https://generativelanguage.googleapis.com/v1beta")
        db.set_setting("openai_model", "gemini-2.5-flash")
        db.set_setting("openai_api_key", "AIza-test-key")
        gem_res = translator.polish("Make this sentence smoother cleanly.", style="academic")
        assert gem_res.polished == "Gemini polished cleanly."
        assert "models/gemini-2.5-flash:generateContent" in recorded_cloud[-1]["url"]
        assert recorded_cloud[-1]["headers"].get("x-goog-api-key") == "AIza-test-key"
        assert "systemInstruction" in recorded_cloud[-1]["json"]

    translator.clear_polish_cache()

    # Live HTTP SSE server without "; charset=utf-8" must NOT produce ISO-8859-1 mojibake on Chinese text
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class _Utf8SseHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                self.rfile.read(length)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for chunk in (
                'data: {"choices":[{"delta":{"content":"这是润色后的"}}]}\n\n',
                'data: {"choices":[{"delta":{"content":"流畅中文表达。"}}]}\n\n',
                "data: [DONE]\n\n",
            ):
                self.wfile.write(chunk.encode("utf-8"))
                self.wfile.flush()

        def log_message(self, *args):
            return None

    sse_srv = HTTPServer(("127.0.0.1", 0), _Utf8SseHandler)
    threading.Thread(target=sse_srv.handle_request, daemon=True).start()
    try:
        db.set_setting("polish_provider", "local")
        db.set_setting("local_base_url", f"http://127.0.0.1:{sse_srv.server_port}/v1")
        db.set_setting("local_model", "test-zh-model")
        zh_chunks: list[str] = []
        zh_res = translator.polish("这个句子需要润色一下。", style="fluent", on_chunk=zh_chunks.append)
        assert zh_res.polished == "这是润色后的流畅中文表达。"
        assert zh_chunks and zh_chunks[-1] == "这是润色后的流畅中文表达。"
    finally:
        sse_srv.server_close()
    translator.clear_polish_cache()
    print("OPT_CLOUD_FORMATS_OK", flush=True)

    # 3) 4-style polish round-trip cycling without lockup & cache release on close + quick local-model toggle
    controller = AppController(app)
    controller.db.set_setting("provider", "mymemory")
    controller.db.set_setting("polish_provider", "local")
    long_sentence = (
        "In manufacturing processes, including sheet metal stamping, the advantages of high production speed, "
        "cost-effective tooling, and consistent component production are counterbalanced by the challenge of "
        "dimensional variability across successive forming batches under fluctuating lubrication conditions."
    )
    cap = CapturedSelection(
        text=long_sentence,
        context="",
        source_app="Microsoft Edge",
        source_title="s10845-024-02453-9.pdf - 个人 - Microsoft Edge",
        method="clipboard",
        editable=False,
    )

    llm_calls: list[str] = []

    def fake_run_polish(
        *,
        base_url,
        api_key,
        model,
        api_format,
        system_prompt,
        user_text,
        is_local,
        is_cjk_source,
        on_chunk,
        cancel_event,
    ):
        llm_calls.append(system_prompt)
        for st_key, (_, _, desc_en) in POLISH_STYLES.items():
            if desc_en[:24] in system_prompt:
                reply = f"[{st_key}] In sheet metal stamping, rapid throughput and economical tooling are offset by dimensional variability."
                if on_chunk:
                    on_chunk(reply)
                return reply, "gemma-4-E2B-it-GGUF"
        return "Polished fallback sentence.", "gemma-4-E2B-it-GGUF"

    controller.translator._run_polish_completion = fake_run_polish  # type: ignore[method-assign]

    def pump(ms: int = 120) -> None:
        deadline = time.time() + ms / 1000.0
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.005)

    # Start in translate mode with a long Chinese result to check zero vertical clipping
    long_tr = TranslationResult(
        source=long_sentence,
        translation=(
            "在包括钣金冲压在内的制造工艺中，高生产速度、经济高效的工装以及一致的零部件生产等优势，"
            "同时也面临着波动润滑条件下连续成形批次间成品件尺寸变异性的挑战，并直接影响最终装配质量与良品率控制。"
        ),
        provider="FreeDict 离线词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="sentence",
        note="本地词典 · 默认优先",
    )
    controller._current_captured = cap
    controller.popup.present_result(cap, long_tr, engine_mode="mymemory")
    pump(120)
    src_top = controller.popup.source_scroll.mapTo(controller.popup, QPoint(0, 0)).y()
    src_bottom = controller.popup.source_scroll.mapTo(
        controller.popup, QPoint(0, controller.popup.source_scroll.height())
    ).y()
    res_top = controller.popup.result_box.mapTo(controller.popup, QPoint(0, 0)).y()
    res_bottom = controller.popup.result_box.mapTo(
        controller.popup, QPoint(0, controller.popup.result_box.height())
    ).y()
    btn_top = controller.popup.save_button.mapTo(controller.popup, QPoint(0, 0)).y()
    if controller.popup._translation_first:
        assert res_bottom < src_top
        assert src_bottom < btn_top
    else:
        assert src_bottom < res_top
        assert res_bottom < btn_top
    assert controller.popup.translation_label.height() >= 40
    assert controller.popup.engine_switch_button.text() == "本地模型"

    # Toggle translation provider quickly to local model and back via UI button
    with patch.object(
        controller.translator,
        "translate",
        return_value=TranslationResult(
            source=long_sentence,
            translation="本地模型译文",
            provider="gemma-4-E2B-it-GGUF",
            source_lang="en",
            target_lang="zh-CN",
            kind="sentence",
            note="本地模型",
        ),
    ):
        controller.popup.engine_switch_button.click()
        pump(120)
        assert controller.db.get_setting("provider") == "local"
        assert controller.popup.engine_switch_button.text() == "用词典"
        controller.popup.engine_switch_button.click()
        pump(120)
        assert controller.db.get_setting("provider") == "mymemory"
        assert controller.popup.engine_switch_button.text() == "本地模型"

    # Switch to polish mode and run all 4 styles, then click back repeatedly without ANY network reuse or lockup
    controller.popup.mode_switch_button.click()
    pump(160)
    for st in ("academic", "concise", "formal"):
        QTest.mouseClick(controller.popup._style_buttons[st], Qt.MouseButton.LeftButton)
        pump(160)
    assert len(llm_calls) == 4

    for cycle_style in ("fluent", "academic", "concise", "formal", "fluent", "concise", "academic"):
        QTest.mouseClick(controller.popup._style_buttons[cycle_style], Qt.MouseButton.LeftButton)
        pump(80)
        expected_label = POLISH_STYLES[cycle_style][0]
        assert controller.popup.kind_pill.text() == expected_label
        assert f"[{cycle_style}]" in controller.popup.translation_label.text()
        assert "已缓存" in controller.popup.status_label.text()
        checked = [k for k, b in controller.popup._style_buttons.items() if b.isChecked()]
        assert checked == [cycle_style]
    assert len(llm_calls) == 4, f"cached switches must not trigger extra requests, got {len(llm_calls)}"

    # Closing the polish popup must release both controller translator cache and popup cache
    assert len(controller.translator._polish_cache) >= 4
    assert len(controller.popup._polish_results) >= 4
    controller.popup.dismiss(animated=False)
    pump(60)
    assert len(controller.translator._polish_cache) == 0
    assert len(controller.popup._polish_results) == 0

    # Short word right after long sentence / fresh display must stay compact without vertical whitespace or scrollbars
    short_cap = CapturedSelection(
        text="seamless",
        context="",
        source_app="Microsoft Edge",
        source_title="s10845-024-02453-9.pdf - 个人 - Microsoft Edge",
        method="clipboard",
    )
    short_tr = TranslationResult(
        source="seamless",
        translation="adj. 无缝的，无接缝的；流畅连贯的，无缝衔接的，天衣无缝的；（皮肤、伤口等）无缝合线的，无伤痕的",
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˈsiːmləs",
    )
    controller.popup.present_loading(short_cap)
    pump(50)
    controller.popup.present_result(short_cap, short_tr, engine_mode="mymemory")
    pump(200)
    assert controller.popup.source_scroll.height() <= 54
    assert controller.popup.result_scroll.height() <= 115
    assert controller.popup._card.height() <= 285
    assert controller.popup.height() <= 320
    assert controller.popup.source_scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert controller.popup.result_scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    # Switching from polish -> "译文" (or calling save_current during polish) must NOT save polished passages into 生词本
    controller.db.set_setting("auto_save", True)
    before_entries = controller.db.stats()["total"]
    controller._start_polish(cap, "fluent")
    pump(160)
    assert controller.db.stats()["total"] == before_entries
    controller.save_current()
    assert controller.db.stats()["total"] == before_entries
    with patch.object(
        controller.translator,
        "translate",
        return_value=TranslationResult(
            source=long_sentence,
            translation="从润色切回查看的译文",
            provider="MyMemory",
            source_lang="en",
            target_lang="zh-CN",
            kind="sentence",
        ),
    ):
        controller.popup.mode_switch_button.click()
        pump(160)
    assert controller.db.stats()["total"] == before_entries, "polish -> translate preview must not auto-save to notebook"

    controller.popup.dismiss(animated=False)
    pump(40)

    controller.quit()
    app.processEvents()
    controller.shutdown()
    db.close()
    print("OPT_CACHE_RELEASE_AND_LAYOUT_OK", flush=True)


def test_v14_constructive_features(app: QApplication) -> None:
    import sqlite3
    import tempfile
    import time
    from unittest.mock import patch
    from app.controller import AppController
    from core.offline_dict import OfflineDictionary
    from core.selection import CapturedSelection
    from core.translator import POLISH_DOMAIN_PRESETS, PolishResult, Translator
    from tools.package_exe import ensure_medium_integrity

    def pump(ms: int = 120) -> None:
        deadline = time.time() + ms / 1000.0
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.005)

    # 1) Enhanced inflection + ECDICT auto-discovery & inspection
    off = OfflineDictionary()
    cands = off._inflection_candidates("studying")
    assert "study" in cands
    assert "run" in off._inflection_candidates("running")
    assert "apply" in off._inflection_candidates("applied")
    ecdict_dir = Path(os.environ["APPDATA"]) / "Shici"
    ecdict_dir.mkdir(parents=True, exist_ok=True)
    ecdict_file = ecdict_dir / "stardict.db"
    conn = sqlite3.connect(str(ecdict_file))
    try:
        conn.execute("CREATE TABLE stardict (word TEXT PRIMARY KEY, phonetic TEXT, translation TEXT)")
        conn.execute("INSERT INTO stardict VALUES ('meticulous', 'məˈtɪkjələs', 'adj. 一丝不苟的；极其细致的')")
        conn.commit()
    finally:
        conn.close()
    try:
        discovered = OfflineDictionary.discover_ecdict()
        assert discovered == ecdict_file
        info = off.inspect(ecdict_file)
        assert info["valid"] is True and info["schema"] == "stardict" and info["count"] == 1
        hit = off.lookup("meticulous")
        assert hit is not None and "一丝不苟" in hit[0] and "ECDICT" in hit[2]
    finally:
        off.close()
        ecdict_file.unlink(missing_ok=True)
    print("OPT_ECDICT_DISCOVERY_OK", flush=True)

    # 2) LaTeX/Markdown/Citation protection & custom domain polish instructions
    db = Database(ROOT / "tests" / "artifacts" / "opt_v14.db")
    db.clear()
    db.set_setting("auto_save_words_only", True)
    db.set_setting("polish_provider", "local")
    db.set_setting("polish_protect_markup", True)
    db.set_setting("polish_custom_prompt", POLISH_DOMAIN_PRESETS["ieee_abstract"][1])
    translator = Translator(db)

    seen_payloads: list[dict] = []

    class _FakeMaskResp:
        status_code = 200
        headers = {"Content-Type": "application/json"}
        text = ""

        def json(self):
            return {
                "model": "gemma-4-E2B-it-GGUF",
                "choices": [
                    {
                        "message": {
                            "content": "Following [KEEP0], the metric improves significantly per [KEEP1] and [KEEP2]."
                        }
                    }
                ],
            }

        def close(self):
            return None

    def fake_mask_post(url, headers=None, json=None, proxies=None, stream=False, timeout=None):
        seen_payloads.append(json or {})
        return _FakeMaskResp()

    raw_academic = r"By \cite{vaswani2017}, the energy $E = mc^2$ improves well [1, 2]."
    with patch.object(translator.session, "post", side_effect=fake_mask_post):
        streamed: list[str] = []
        p_res = translator.polish(raw_academic, style="academic", on_chunk=streamed.append)
    user_sent = seen_payloads[-1]["messages"][1]["content"]
    sys_sent = seen_payloads[-1]["messages"][0]["content"]
    assert "[KEEP0]" in user_sent and "[KEEP1]" in user_sent and "[KEEP2]" in user_sent
    assert r"\cite{vaswani2017}" not in user_sent
    assert "Extra requirement: Use crisp, objective academic phrasing" in sys_sent
    assert r"\cite{vaswani2017}" in p_res.polished
    assert "$E = mc^2$" in p_res.polished
    assert "[1, 2]" in p_res.polished
    assert streamed and "$E = mc^2$" in streamed[-1]
    print("OPT_MARKUP_PROTECT_CUSTOM_OK", flush=True)

    # 3) Smart auto-save (words/phrases auto-save, full sentences skip auto-save),
    #    inline polish Diff highlight toggle, and Replace + Undo recovery
    controller = AppController(app)
    controller.db.set_setting("auto_save", True)
    controller.db.set_setting("auto_save_words_only", True)
    baseline_total = controller.db.stats()["total"]

    sent_cap = CapturedSelection(
        text="This experimental setup guarantees high accuracy under dynamic loads.",
        source_app="Edge",
        method="clipboard",
    )
    sent_tr = TranslationResult(
        source=sent_cap.text,
        translation="该实验装置在动态载荷下可保证高精度。",
        provider="MyMemory",
        source_lang="en",
        target_lang="zh-CN",
        kind="sentence",
    )
    controller._translate_token += 1
    controller._current_captured = sent_cap
    controller._on_translation_result(controller._translate_token, sent_tr, allow_auto_save=True)
    pump(60)
    assert controller.db.stats()["total"] == baseline_total, "sentence should not auto-save when auto_save_words_only is True"
    assert controller.popup.save_button.isEnabled() is True

    word_cap = CapturedSelection(text="ephemeral", source_app="Edge", method="clipboard")
    word_tr = TranslationResult(
        source="ephemeral",
        translation="adj. 短暂的",
        provider="FreeDict 离线词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ɪˈfemərəl",
    )
    controller._translate_token += 1
    controller._current_captured = word_cap
    controller._on_translation_result(controller._translate_token, word_tr, allow_auto_save=True)
    pump(60)
    assert controller.db.stats()["total"] == baseline_total + 1

    # Diff view toggle renders rich HTML while copy/replace keeps pure plain polished text
    diff_cap = CapturedSelection(
        text="This approach basically works good.",
        source_app="记事本",
        hwnd=54321,
        method="clipboard",
        editable=True,
    )
    diff_res = PolishResult(
        source="This approach basically works good.",
        polished="This approach works effectively.",
        style="fluent",
        style_label="自然流畅",
        provider="gemma-4-E2B-it-GGUF",
        language="en",
    )
    controller._current_captured = diff_cap
    controller._current_polish_result = diff_res
    controller.popup.present_polished(diff_cap, diff_res)
    pump(60)
    assert controller.popup.diff_toggle_chip.isVisible()
    assert controller.popup.diff_toggle_chip.isChecked() is True
    assert controller.popup.translation_label.textFormat() == Qt.TextFormat.RichText
    assert "<span" in controller.popup.translation_label.text()
    controller.popup.diff_toggle_chip.click()
    pump(60)
    assert controller.popup.diff_toggle_chip.isChecked() is False
    assert controller.popup.translation_label.textFormat() == Qt.TextFormat.PlainText
    assert controller.popup.translation_label.text() == diff_res.polished
    controller.popup.diff_toggle_chip.click()
    pump(60)
    assert controller.popup.diff_toggle_chip.isChecked() is True
    assert controller.popup.translation_label.textFormat() == Qt.TextFormat.RichText
    controller.popup.save_button.click()
    pump(40)
    assert QApplication.clipboard().text() == diff_res.polished

    # Replace + Undo recovery
    with patch("app.controller.replace_selection", return_value=(True, "")) as mock_rep:
        controller.replace_current_polish()
        mock_rep.assert_called_once_with(diff_cap, diff_res.polished)
        assert controller._undo_replace_action is not None and controller._undo_replace_action.isEnabled()
        controller.undo_last_replace()
        assert mock_rep.call_count == 2
        assert mock_rep.call_args_list[1].args == (diff_cap, diff_cap.text)
        assert controller._undo_replace_action.isEnabled() is False

    # Settings load/save preserves all new v1.4 preferences
    page = SettingsPage(db)
    page.load()
    assert page.polish_protect_switch.isChecked() is True
    assert page.auto_save_words_only_switch.isChecked() is True
    page.auto_save_words_only_switch.setChecked(False)
    assert page.save(show_message=False) is True
    assert db.get_bool("auto_save_words_only") is False
    page.close()

    # Medium integrity ACL helper works cleanly on a temp directory
    tmp_bundle = Path(tempfile.mkdtemp(prefix="shici_acl_"))
    ok_acl, _ = ensure_medium_integrity(tmp_bundle)
    assert ok_acl is True
    print("OPT_V14_CONSTRUCTIVE_FEATURES_OK", flush=True)

    controller.quit()
    app.processEvents()
    controller.shutdown()
    db.close()


def test_frameless_aero_snap_and_zero_border_max(app: QApplication) -> None:
    import ctypes
    import sys
    from ctypes import wintypes
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QGuiApplication
    from ui.mainwindow import (
        GWL_STYLE,
        HTCAPTION,
        HTCLIENT,
        HTTOP,
        WM_NCHITTEST,
        WS_CAPTION,
        WS_MAXIMIZEBOX,
        WS_THICKFRAME,
    )

    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        print("OPT_AERO_SNAP_SKIPPED_OFFSCREEN", flush=True)
        return

    db = Database(ROOT / "tests" / "artifacts" / "opt_win_chrome.db")
    db.clear()
    win = MainWindow(db)
    win.show()
    app.processEvents()

    user32 = ctypes.windll.user32
    hwnd = wintypes.HWND(int(win.winId()))
    get_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    style = int(get_style(hwnd, GWL_STYLE))
    assert bool(style & WS_THICKFRAME)
    assert bool(style & WS_MAXIMIZEBOX)
    assert bool(style & WS_CAPTION)

    win_rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(win_rect))
    dpr = win.devicePixelRatioF() or 1.0
    tb_mid = win.title_bar.mapTo(win, QPoint(win.title_bar.width() // 2, win.title_bar.height() // 2))
    px = int(win_rect.left + tb_mid.x() * dpr)
    py = int(win_rect.top + tb_mid.y() * dpr)
    assert (
        user32.SendMessageW(hwnd, WM_NCHITTEST, 0, ((py & 0xFFFF) << 16) | (px & 0xFFFF))
        == HTCAPTION
    )

    mb_mid = win.title_bar.max_button.mapTo(win, win.title_bar.max_button.rect().center())
    mx = int(win_rect.left + mb_mid.x() * dpr)
    my = int(win_rect.top + mb_mid.y() * dpr)
    assert (
        user32.SendMessageW(hwnd, WM_NCHITTEST, 0, ((my & 0xFFFF) << 16) | (mx & 0xFFFF))
        == HTCLIENT
    )

    assert (
        user32.SendMessageW(hwnd, WM_NCHITTEST, 0, (((win_rect.top + 1) & 0xFFFF) << 16) | (px & 0xFFFF))
        == HTTOP
    )

    # Toggle maximize via native ShowWindow path -> IsZoomed=True and zero 1px border around Sidebar/Shell
    win._toggle_maximize()
    app.processEvents()
    assert bool(user32.IsZoomed(hwnd))
    assert win.isMaximized()
    assert win.shell.property("chromeMaximized") == "true"
    assert win.sidebar.x() == 0 and win.sidebar.y() == 0
    assert win.sidebar.height() == win.shell.height()

    win._toggle_maximize()
    app.processEvents()
    assert not bool(user32.IsZoomed(hwnd))
    assert not win.isMaximized()
    assert win.shell.property("chromeMaximized") == "false"

    # CloseButton must blend flat into TitleBar just like min/max buttons (no white native border box)
    tb_img = win.title_bar.grab().toImage()
    tb_img.save(str(ROOT / "tests" / "artifacts" / "verify_titlebar.png"))
    min_pt = win.title_bar.min_button.geometry().topLeft()
    cls_pt = win.title_bar.close_button.geometry().topLeft()
    c_min = tb_img.pixelColor(min_pt.x() + 2, min_pt.y() + 2)
    c_cls = tb_img.pixelColor(cls_pt.x() + 2, cls_pt.y() + 2)
    assert c_min == c_cls, f"CloseButton corner {c_cls.name()} differs from min button {c_min.name()}"

    win.quit()
    win.close()
    db.close()
    print("OPT_AERO_SNAP_ZERO_BORDER_MAX_OK", flush=True)


def test_ocr_does_not_activate_main_window(app: QApplication) -> None:
    import ctypes
    import sys
    import time
    from unittest.mock import patch
    from PySide6.QtGui import QGuiApplication, QImage
    from app.controller import AppController
    from core.selection import WindowInfo
    from ui.screen_capture import ScreenCaptureOverlay

    db_path = ROOT / "tests" / "artifacts" / "opt_ocr_focus.db"
    db = Database(db_path)
    db.clear()

    def pump(ms: int) -> None:
        deadline = time.monotonic() + ms / 1000.0
        while time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)

    with patch("app.controller.Database", return_value=db):
        controller = AppController(app)
    instant_tr = TranslationResult(
        source="seamless",
        translation="无缝的；流畅的",
        provider="FreeDict 离线词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˈsiːmləs",
    )
    try:
        controller.window.show()
        app.processEvents()

        with (
            patch.object(controller.translator, "translate", return_value=instant_tr),
            patch("app.controller.get_window_info", return_value=WindowInfo(hwnd=0, process_name="msedge.exe", title="Edge")),
        ):
            # 1. Minimized MainWindow: start OCR -> valid crop -> OCR result -> dismiss popup
            #    MainWindow must stay minimized and must never call show_main() or re-open.
            controller.window.showMinimized()
            app.processEvents()
            with patch.object(controller, "show_main", wraps=controller.show_main) as mock_show:
                with patch.object(ScreenCaptureOverlay, "start"):
                    controller.start_ocr_capture()
                    assert controller._ocr_main_was_visible is False
                    assert controller.window.isMinimized() is True
                    crop = QImage(32, 32, QImage.Format.Format_ARGB32)
                    crop.fill(0xFFFFFFFF)
                    with patch("app.controller.OCRWorker") as mock_ocr:
                        mock_ocr.return_value.isRunning.return_value = False
                        controller._on_ocr_region(crop)
                        assert mock_ocr.called
                    controller._ocr_worker = None
                    controller._on_ocr_finished(controller._ocr_token, "seamless", 0.96)
                    pump(50)
                    controller.popup.dismiss()
                    pump(50)
                    assert mock_show.call_count == 0
                    assert controller.window.isMinimized() is True

            # 2. Hidden MainWindow (in system tray): OCR finish + popup dismiss stays hidden
            controller.window.hide()
            app.processEvents()
            with patch.object(controller, "show_main", wraps=controller.show_main) as mock_show:
                with patch.object(ScreenCaptureOverlay, "start"):
                    controller.start_ocr_capture()
                    crop = QImage(32, 32, QImage.Format.Format_ARGB32)
                    crop.fill(0xFFFFFFFF)
                    with patch("app.controller.OCRWorker") as mock_ocr:
                        mock_ocr.return_value.isRunning.return_value = False
                        controller._on_ocr_region(crop)
                    controller._ocr_worker = None
                    controller._on_ocr_finished(controller._ocr_token, "seamless", 0.95)
                    pump(50)
                    controller.popup.dismiss()
                    pump(50)
                    assert mock_show.call_count == 0
                    assert controller.window.isVisible() is False

        with patch.object(controller.translator, "translate", return_value=instant_tr):
            # 3. Active foreground MainWindow -> user cancels with Esc before capturing -> restores MainWindow
            controller.show_main()
            app.processEvents()
            pump(40)
            assert controller.window.isVisible() is True and not controller.window.isMinimized()
            with patch.object(controller.window, "isActiveWindow", return_value=True):
                with patch.object(ScreenCaptureOverlay, "start"):
                    controller.start_ocr_capture()
                    assert controller._ocr_main_was_visible is True
                    assert controller.window.isVisible() is False
                    controller._on_ocr_cancelled()
                    pump(40)
                    assert controller.window.isVisible() is True

            # 4. Active foreground MainWindow -> valid OCR region captured -> dismiss popup does NOT re-pop MainWindow
            controller.show_main()
            app.processEvents()
            with patch.object(controller.window, "isActiveWindow", return_value=True):
                with patch.object(ScreenCaptureOverlay, "start"):
                    controller.start_ocr_capture()
                    assert controller._ocr_main_was_visible is True
                    crop = QImage(32, 32, QImage.Format.Format_ARGB32)
                    crop.fill(0xFFFFFFFF)
                    with patch("app.controller.OCRWorker") as mock_ocr:
                        mock_ocr.return_value.isRunning.return_value = False
                        controller._on_ocr_region(crop)
                    controller._ocr_worker = None
                    assert controller._ocr_main_was_visible is False
                    controller._on_ocr_finished(controller._ocr_token, "seamless", 0.95)
                    pump(50)
                    controller.popup.dismiss()
                    pump(50)
                    assert controller.window.isVisible() is False

            # 5. Background MainWindow (isVisible=True, isActiveWindow=False): real overlay open/close + OCR finish + dismiss
            #    MainWindow must neither be hidden nor promoted to Win32 foreground.
            controller.show_main()
            app.processEvents()
            pump(40)
            main_hwnd = int(controller.window.winId())
            with patch.object(controller.window, "isActiveWindow", return_value=False):
                with patch.object(controller, "show_main", wraps=controller.show_main) as mock_show:
                    controller.start_ocr_capture()
                    assert controller._ocr_main_was_visible is False
                    pump(220)
                    overlay = controller._overlay
                    assert overlay is not None
                    crop = QImage(32, 32, QImage.Format.Format_ARGB32)
                    crop.fill(0xFFFFFFFF)
                    with patch("app.controller.OCRWorker") as mock_ocr:
                        mock_ocr.return_value.isRunning.return_value = False
                        overlay.selected.emit(crop)
                        overlay.close()
                    del overlay
                    controller._ocr_worker = None
                    pump(60)
                    controller._on_ocr_finished(controller._ocr_token, "seamless", 0.95)
                    pump(60)
                    controller.popup.dismiss()
                    pump(60)
                    assert mock_show.call_count == 0
                    if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
                        fg = int(ctypes.windll.user32.GetForegroundWindow() or 0)
                        if controller._last_foreign_hwnd:
                            assert fg != main_hwnd
    finally:
        controller.quit()
        app.processEvents()
        controller.shutdown()
        db.close()
    print("OPT_OCR_NO_MAIN_POPUP_OK", flush=True)


def test_tray_menu_all_actions(app: QApplication) -> None:
    import time
    from unittest.mock import patch
    from app.controller import AppController
    from core.selection import WindowInfo
    from core.translator import PolishResult
    from ui.screen_capture import ScreenCaptureOverlay

    db_path = ROOT / "tests" / "artifacts" / "opt_tray_menu.db"
    db = Database(db_path)
    db.clear()
    db.add_or_update_entry("serendipity", "意外发现珍宝的运气", phonetic="/ˌserənˈdɪpəti/")

    def pump(ms: int) -> None:
        deadline = time.monotonic() + ms / 1000.0
        while time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)

    with patch("app.controller.Database", return_value=db):
        controller = AppController(app)

    try:
        menu = controller._tray_menu
        assert menu is not None, "tray menu not created"
        actions = {act.text(): act for act in menu.actions() if not act.isSeparator()}
        expected_labels = {
            "打开拾词",
            "翻译选中文字",
            "润色选中文字",
            "撤销上次替换（还原原文）",
            "截图 OCR",
            "界面卡片温故",
            "落词悬浮复习",
            "收起桌面落词",
            "显示悬浮球",
            "翻译：本地词典优先",
            "翻译：本地大模型",
            "翻译：云端大模型",
            "开机自启动",
            "设置",
            "退出拾词",
        }
        assert expected_labels.issubset(actions.keys()), f"missing actions: {expected_labels - set(actions)}"

        # Capture visual snapshot of initial tray menu (checkmarks & disabled Undo styling)
        menu.ensurePolished()
        menu.adjustSize()
        menu.grab().save(str(ROOT / "tests" / "artifacts" / "verify_tray_menu.png"))

        # Check initial states
        assert actions["撤销上次替换（还原原文）"].isEnabled() is False
        assert actions["收起桌面落词"].isVisible() is False
        assert actions["显示悬浮球"].isChecked() is True
        assert not actions["显示悬浮球"].icon().isNull()
        assert actions["翻译：本地词典优先"].isChecked() is True
        assert not actions["翻译：本地词典优先"].icon().isNull()
        assert actions["翻译：本地大模型"].isChecked() is False
        assert actions["翻译：本地大模型"].icon().isNull()
        assert actions["翻译：云端大模型"].isChecked() is False

        # 1. 打开拾词
        controller.window.hide()
        app.processEvents()
        actions["打开拾词"].trigger()
        pump(40)
        assert controller.window.isVisible() is True

        # 2 & 3. 翻译选中文字 / 润色选中文字 even when Windows Shell_TrayWnd (explorer taskbar) has foreground focus
        controller._last_foreign_hwnd = 999888
        shell_info = WindowInfo(hwnd=777666, pid=100, process_name="explorer.exe", title="")
        tr_cap = CapturedSelection(
            text="seamless",
            source_app="Microsoft Edge",
            hwnd=999888,
            method="clipboard",
            editable=True,
        )
        tr_res = TranslationResult(
            source="seamless",
            translation="无缝的",
            provider="FreeDict 离线词典",
            source_lang="en",
            target_lang="zh-CN",
            kind="word",
        )
        pol_res = PolishResult(
            source="seamless",
            polished="effortless and integrated",
            style="fluent",
            style_label="自然流畅",
            provider="gemma-4-E2B-it-GGUF",
            language="en",
        )
        with (
            patch("app.controller.get_window_info", return_value=shell_info),
            patch("app.controller.is_own_window", return_value=False),
            patch("app.controller.is_system_shell_window", return_value=True),
            patch("app.controller.capture_selection", return_value=tr_cap) as mock_cap,
            patch.object(controller.translator, "translate", return_value=tr_res),
            patch.object(controller.translator, "polish", return_value=pol_res),
        ):
            # Foreground monitor must not overwrite _last_foreign_hwnd with Shell_TrayWnd
            controller._remember_foreground()
            assert controller._last_foreign_hwnd == 999888

            actions["翻译选中文字"].trigger()
            pump(120)
            assert mock_cap.call_args_list[-1].kwargs["preferred_hwnd"] == 999888
            assert controller.popup.isVisible() and controller.popup._mode == "translate"

            actions["润色选中文字"].trigger()
            pump(120)
            assert mock_cap.call_args_list[-1].kwargs["preferred_hwnd"] == 999888
            assert controller.popup.isVisible() and controller.popup._mode == "polish"

        # 4. 撤销上次替换（还原原文）
        controller._current_captured = tr_cap
        controller._current_polish_result = pol_res
        with patch("app.controller.replace_selection", return_value=(True, "")) as mock_rep:
            controller.replace_current_polish()
            assert actions["撤销上次替换（还原原文）"].isEnabled() is True
            actions["撤销上次替换（还原原文）"].trigger()
            pump(40)
            assert mock_rep.call_count == 2
            assert mock_rep.call_args_list[1].args == (tr_cap, tr_cap.text)
            assert actions["撤销上次替换（还原原文）"].isEnabled() is False

        # 5. 截图 OCR
        with patch.object(ScreenCaptureOverlay, "start") as mock_overlay_start:
            actions["截图 OCR"].trigger()
            pump(220)
            assert mock_overlay_start.called
            if controller._overlay:
                controller._overlay.close()
                controller._overlay = None
            pump(30)

        # 6, 7 & 8. 落词悬浮复习(无到期提示 + 有到期发射) -> 收起桌面落词 visible -> 收起 -> 界面卡片温故
        with patch.object(controller, "_toast") as mock_toast:
            actions["落词悬浮复习"].trigger()
            pump(40)
            assert controller.review_rain.count() == 0
            assert mock_toast.called and "待温故" in mock_toast.call_args.args[0]

        with db._lock:
            db.conn.execute("UPDATE entries SET due_at = '2020-01-01T00:00:00+00:00'")
            db.conn.commit()
        controller.refresh_due()
        actions["落词悬浮复习"].trigger()
        pump(80)
        assert controller.review_rain.count() > 0
        assert actions["收起桌面落词"].isVisible() is True
        actions["收起桌面落词"].trigger()
        pump(50)
        assert controller.review_rain.count() == 0
        assert actions["收起桌面落词"].isVisible() is False

        actions["界面卡片温故"].trigger()
        pump(50)
        assert controller.window.isVisible() is True
        assert controller.window.PAGE_ORDER[controller.window.stack.currentIndex()] == "review"

        # 9. 显示悬浮球 toggle
        actions["显示悬浮球"].trigger()
        pump(30)
        assert actions["显示悬浮球"].isChecked() is False
        assert actions["显示悬浮球"].icon().isNull()
        assert db.get_bool("show_orb") is False
        assert controller.orb.isVisible() is False
        actions["显示悬浮球"].trigger()
        pump(30)
        assert actions["显示悬浮球"].isChecked() is True
        assert not actions["显示悬浮球"].icon().isNull()
        assert db.get_bool("show_orb") is True
        assert controller.orb.isVisible() is True

        # 10, 11, 12. 三个翻译源互斥切换 + 勾选项图标同步
        actions["翻译：本地大模型"].trigger()
        pump(30)
        assert db.get_setting("provider") == "local"
        assert actions["翻译：本地大模型"].isChecked() is True
        assert not actions["翻译：本地大模型"].icon().isNull()
        assert actions["翻译：本地词典优先"].isChecked() is False
        assert actions["翻译：本地词典优先"].icon().isNull()

        actions["翻译：云端大模型"].trigger()
        pump(30)
        assert db.get_setting("provider") == "openai"
        assert actions["翻译：云端大模型"].isChecked() is True
        assert not actions["翻译：云端大模型"].icon().isNull()
        assert actions["翻译：本地大模型"].isChecked() is False

        actions["翻译：本地词典优先"].trigger()
        pump(30)
        assert db.get_setting("provider") == "mymemory"
        assert actions["翻译：本地词典优先"].isChecked() is True

        # 13. 开机自启动 toggle (mock registry helper so host registry stays untouched)
        with (
            patch("app.controller.set_autostart", return_value=(True, "")) as mock_auto,
            patch("app.controller.is_autostart_enabled", return_value=False),
        ):
            target_state = not actions["开机自启动"].isChecked()
            actions["开机自启动"].trigger()
            pump(30)
            mock_auto.assert_called_with(target_state)
            assert actions["开机自启动"].isChecked() is target_state
            assert bool(not actions["开机自启动"].icon().isNull()) is target_state
            # Restore original setting
            actions["开机自启动"].trigger()
            pump(30)

        # 14. 设置
        actions["设置"].trigger()
        pump(40)
        assert controller.window.isVisible() is True
        assert controller.window.PAGE_ORDER[controller.window.stack.currentIndex()] == "settings"

        # 15. 退出拾词
        with patch.object(controller, "quit", wraps=controller.quit) as mock_quit:
            actions["退出拾词"].trigger()
            pump(30)
            assert mock_quit.call_count == 1
    finally:
        app.processEvents()
        controller.shutdown()
        db.close()
    print("OPT_TRAY_MENU_ALL_ACTIONS_OK", flush=True)


def test_popup_direct_engine_switching_on_error_and_result(app: QApplication) -> None:
    import time
    from unittest.mock import patch
    from app.controller import AppController

    db_path = ROOT / "tests" / "artifacts" / "opt_popup_engine_switch.db"
    db = Database(db_path)
    db.clear()
    db.set_setting("provider", "local")

    def pump(ms: int) -> None:
        deadline = time.monotonic() + ms / 1000.0
        while time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)

    with patch("app.controller.Database", return_value=db):
        controller = AppController(app)

    try:
        cap = CapturedSelection(
            text="Flow Legend",
            source_app="Microsoft Edge",
            method="clipboard",
        )
        controller._translate_token += 1
        controller._current_captured = cap
        controller._on_translation_failed(
            controller._translate_token,
            "无法连接本地模型服务（http://127.0.0.1:8081/v1），请先启动本地模型",
            "ConnectionRefusedError",
        )
        pump(60)

        # On local-model failure, error popup must show active engine bar,
        # reflect "用词典" (NOT "本地模型") on engine_switch_button, and update provider_chip.
        assert controller.popup.engine_bar.isVisible() is True
        assert controller.popup._engine_buttons["local"].isChecked() is True
        assert controller.popup.provider_chip.isVisible() is True
        assert "本地模型" in controller.popup.provider_chip.text()
        assert controller.popup.engine_switch_button.text() == "用词典"
        assert "设置" not in controller.popup.status_label.text()
        controller.popup.grab().save(str(ROOT / "tests" / "artifacts" / "verify_error_engine_switch.png"))

        # Click "云端大模型" chip directly on the error popup -> switches provider + re-translates cleanly
        seen_providers: list[str] = []

        def fake_translate(text: str, *_a, **_k):
            p = controller.db.get_setting("provider", "")
            seen_providers.append(p)
            return TranslationResult(
                source=text,
                translation="图例流（云端）" if p == "openai" else "图例流（词典）",
                provider="AI 翻译" if p == "openai" else "FreeDict 离线词典",
                source_lang="en",
                target_lang="zh-CN",
                kind="phrase",
            )

        with patch.object(controller.translator, "translate", side_effect=fake_translate):
            QTest.mouseClick(controller.popup._engine_buttons["openai"], Qt.MouseButton.LeftButton)
            pump(140)
            assert controller.db.get_setting("provider") == "openai"
            assert seen_providers and seen_providers[-1] == "openai"
            assert controller.popup.engine_bar.isVisible() is False
            assert controller.popup.provider_chip.isVisible() is True
            assert "云端模型" in controller.popup.provider_chip.text()
            if controller._cloud_provider_action is not None:
                assert controller._cloud_provider_action.isChecked() is True

            # Header provider_chip menu also allows picking "本地词典优先" directly in result view
            from PySide6.QtCore import QTimer
            from PySide6.QtWidgets import QMenu

            seen_menu_labels: list[str] = []

            def pick_live_menu_item() -> None:
                popup_menu = QApplication.activePopupWidget()
                if isinstance(popup_menu, QMenu):
                    seen_menu_labels.extend(a.text() for a in popup_menu.actions() if a.text())
                    target = next(
                        (a for a in popup_menu.actions() if a.text() == "本地词典优先"),
                        None,
                    )
                    if target is not None:
                        popup_menu.setActiveAction(target)
                        QTest.keyClick(popup_menu, Qt.Key.Key_Return)
                        return
                    popup_menu.close()

            QTimer.singleShot(60, pick_live_menu_item)
            QTimer.singleShot(450, lambda: QApplication.activePopupWidget() and QApplication.activePopupWidget().close())
            controller.popup.provider_chip.click()
            pump(140)
            assert seen_menu_labels == ["本地词典优先", "本地大模型", "云端大模型", "DeepL"]
            assert controller.db.get_setting("provider") == "mymemory"
            assert seen_providers[-1] == "mymemory"
            assert "词典优先" in controller.popup.provider_chip.text()
            assert controller.popup.engine_switch_button.text() == "本地模型"
            if controller._dict_provider_action is not None:
                assert controller._dict_provider_action.isChecked() is True
    finally:
        controller.quit()
        app.processEvents()
        controller.shutdown()
        db.close()
    print("OPT_POPUP_ENGINE_SWITCH_OK", flush=True)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())

    test_batch_delete_via_button_click(app)
    test_translation_popup_smooth_transition(app)
    test_popup_pin_and_outside_dismiss(app)
    test_auto_select_default_and_migration(app)
    test_mouse_hotkeys(app)
    test_dual_review_modes(app)
    test_floating_rain_corners_close_and_effects(app)
    test_autostart_registry(app)
    test_local_api_polish_and_ctrl_hygiene(app)
    test_cache_layout_cloud_formats_and_local_dict(app)
    test_v14_constructive_features(app)
    test_frameless_aero_snap_and_zero_border_max(app)
    test_ocr_does_not_activate_main_window(app)
    test_tray_menu_all_actions(app)
    test_popup_direct_engine_switching_on_error_and_result(app)
    print("ALL_OPTIMIZATIONS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
