"""Targeted regressions for focus checks, delayed clipboard restore, mouse hook readiness,
single-instance listen handling and explicit polish source pinning."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEMP_ROOT = tempfile.mkdtemp(prefix="shici_regressions_")
os.environ["APPDATA"] = _TEMP_ROOT

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QApplication

import main as main_mod
from app.controller import AppController
from core import selection as selection_mod
from core.database import Database, polish_provider_is_explicit
from core.hotkey import _MouseHotkeyMonitor, kernel32
from core.selection import CapturedSelection
from core.translator import Translator
from ui.settings import SettingsPage


def _pump(app: QApplication, milliseconds: int) -> None:
    deadline = time.monotonic() + milliseconds / 1000.0
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 10)
        time.sleep(0.01)


def _configure_llms(db: Database) -> None:
    db.set_setting("local_base_url", "http://127.0.0.1:8081/v1")
    db.set_setting("local_model", "local-model")
    db.set_setting("openai_base_url", "https://cloud.example.test/v1")
    db.set_setting("openai_model", "cloud-model")
    db.set_setting("openai_api_key", "sk-cloud")
    db.set_setting("openai_format", "openai")


# ---------------------------------------------------------------- 1) focus guard


class _FakeWindowApi:
    def __init__(self, foreground: int, roots=None, owners=None, children=()):
        self.foreground = foreground
        self.roots = roots or {}
        self.owners = owners or {}
        self.children = set(children)

    def GetForegroundWindow(self):
        return self.foreground

    def GetAncestor(self, hwnd: int, flag: int):
        if flag == 2:
            return self.roots.get(hwnd, hwnd)
        if flag == 3:
            return self.owners.get(hwnd, hwnd)
        return hwnd

    def IsChild(self, parent: int, child: int) -> bool:
        return (parent, child) in self.children


def test_capture_selection_checks_foreground(app: QApplication) -> None:
    # Failed focus + unrelated foreground window must not send Ctrl+C.
    fake = _FakeWindowApi(foreground=9000)
    calls = {"force": 0, "ctrl_c": 0}
    info = SimpleNamespace(pid=987654, app_name="Other", title="Other")
    with (
        patch.object(selection_mod, "user32", fake),
        patch.object(
            selection_mod,
            "force_foreground",
            side_effect=lambda hwnd: calls.__setitem__("force", calls["force"] + 1) or False,
        ),
        patch.object(selection_mod, "get_window_info", return_value=info),
        patch.object(selection_mod, "inspect_editable", return_value=(True, "")),
        patch.object(selection_mod, "_word_selection", return_value=None),
        patch.object(
            selection_mod,
            "_send_ctrl_c",
            side_effect=lambda: calls.__setitem__("ctrl_c", calls["ctrl_c"] + 1),
        ),
    ):
        result = selection_mod.capture_selection(1234)
    assert result.text == "", result
    assert calls["force"] == 1, calls
    assert calls["ctrl_c"] == 0, calls

    # Child control target is foreground-equivalent to its top-level foreground parent.
    clipboard = app.clipboard()
    clipboard.setText("ORIGINAL_CLIP")
    fake_child = _FakeWindowApi(foreground=100, roots={100: 100, 200: 100})
    with (
        patch.object(selection_mod, "user32", fake_child),
        patch.object(selection_mod, "force_foreground") as mock_force,
        patch.object(selection_mod, "get_window_info", return_value=info),
        patch.object(selection_mod, "inspect_editable", return_value=(True, "")),
        patch.object(selection_mod, "_word_selection", return_value=None),
        patch.object(
            selection_mod,
            "_send_ctrl_c",
            side_effect=lambda: clipboard.setText("SELECTED_TEXT"),
        ),
        patch.object(selection_mod, "_wait_for_clipboard_text", return_value="SELECTED_TEXT"),
    ):
        result = selection_mod.capture_selection(200)
    assert result.text == "SELECTED_TEXT", result
    mock_force.assert_not_called()
    assert clipboard.text() == "ORIGINAL_CLIP"

    # Owner/popup and parent/child equivalence are recognized by the helper.
    fake_owner = _FakeWindowApi(foreground=300, roots={1000: 1000, 300: 300}, owners={1000: 50, 300: 50})
    with patch.object(selection_mod, "user32", fake_owner):
        assert selection_mod._is_foreground_for(1000) is True
    fake_is_child = _FakeWindowApi(foreground=400, roots={100: 100, 400: 400}, children={(400, 100)})
    with patch.object(selection_mod, "user32", fake_is_child):
        assert selection_mod._is_foreground_for(100) is True
    fake_unrelated = _FakeWindowApi(foreground=500, roots={100: 100, 500: 500})
    with patch.object(selection_mod, "user32", fake_unrelated):
        assert selection_mod._is_foreground_for(100) is False
    print("REG_CAPTURE_FOREGROUND_OK", flush=True)


# ------------------------------------------------- 2) delayed clipboard restore


def test_replace_selection_delays_and_guards_restore(app: QApplication) -> None:
    clipboard = app.clipboard()
    captured = CapturedSelection(
        text="old text",
        source_app="SlowEditor",
        hwnd=4242,
        method="clipboard",
        editable=True,
    )
    paste_texts: list[str] = []
    fake_user32 = SimpleNamespace(IsWindow=lambda hwnd: True)

    def fake_ctrl_v() -> None:
        paste_texts.append(clipboard.text())

    with (
        patch.object(selection_mod, "user32", fake_user32),
        patch.object(selection_mod, "force_foreground", return_value=True),
        patch.object(selection_mod, "inspect_editable", return_value=(True, "")),
        patch.object(selection_mod, "_send_ctrl_v", side_effect=fake_ctrl_v),
    ):
        clipboard.setText("OLD_CLIP")
        ok, message = selection_mod.replace_selection(captured, "NEW_CLIP")
        assert ok is True and message == "", (ok, message)
        assert paste_texts == ["NEW_CLIP"], paste_texts
        # Clipboard must not be restored immediately after Ctrl+V; slow apps may
        # still be reading it.
        assert clipboard.text() == "NEW_CLIP", repr(clipboard.text())
        _pump(app, 250)
        assert clipboard.text() == "NEW_CLIP", repr(clipboard.text())
        _pump(app, 750)
        assert clipboard.text() == "OLD_CLIP", repr(clipboard.text())

        # A quick second replacement before the first restore fires still keeps
        # the original pre-replacement clipboard as the restore target.
        clipboard.setText("OLD_CHAIN_CLIP")
        ok, message = selection_mod.replace_selection(captured, "TEMP_ONE")
        assert ok is True and message == "", (ok, message)
        ok, message = selection_mod.replace_selection(captured, "TEMP_TWO")
        assert ok is True and message == "", (ok, message)
        assert clipboard.text() == "TEMP_TWO", repr(clipboard.text())
        _pump(app, 950)
        assert clipboard.text() == "OLD_CHAIN_CLIP", repr(clipboard.text())

        # If something else writes the clipboard after paste, the delayed restore
        # must not overwrite the newer content with the old snapshot.
        clipboard.setText("OLD_CLIP_2")
        ok, message = selection_mod.replace_selection(captured, "TEMP_CLIP")
        assert ok is True and message == "", (ok, message)
        assert clipboard.text() == "TEMP_CLIP", repr(clipboard.text())
        clipboard.setText("USER_NEW_CLIP")
        _pump(app, 1000)
        assert clipboard.text() == "USER_NEW_CLIP", repr(clipboard.text())
    print("REG_REPLACE_ASYNC_RESTORE_OK", flush=True)


# ----------------------------------------------------------- 3) mouse hook state


class _FailingHookMonitor(_MouseHotkeyMonitor):
    def run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._hook = None
        self._ready.set()
        self._thread_id = 0


class _SlowHookMonitor(_MouseHotkeyMonitor):
    def run(self) -> None:
        time.sleep(0.85)
        self._ready.set()


class _GoodHookMonitor(_MouseHotkeyMonitor):
    def run(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        self._hook = 1
        self._ready.set()
        while not self._stop:
            time.sleep(0.01)
        self._hook = None
        self._thread_id = 0


def test_mouse_hook_registration_failure_rolls_back() -> None:
    monitor = _FailingHookMonitor()
    assert monitor.register_binding(1, 0, "MouseX1") is False
    assert monitor._bindings == {}, monitor._bindings
    assert monitor._hook is None
    assert monitor._ready.is_set()

    slow = _SlowHookMonitor()
    started = time.monotonic()
    assert slow.register_binding(2, 0, "MouseX2") is False
    assert time.monotonic() - started >= 0.55
    assert slow._bindings == {}, slow._bindings
    assert slow._hook is None
    assert slow.wait(500) is True

    good = _GoodHookMonitor()
    try:
        assert good.register_binding(3, 0, "MouseX1") is True
        assert good._bindings[3] == (0, "MouseX1")
        assert good._hook == 1
        # Duplicate combo for another id is still rejected without rollback.
        assert good.register_binding(4, 0, "MouseX1") is False
        assert good._bindings.get(3) == (0, "MouseX1")
        assert good.register_binding(4, 0, "MouseX2") is True
        assert good._bindings.get(4) == (0, "MouseX2")
    finally:
        good.unregister_binding(3)
        good.unregister_binding(4)
        if good.isRunning():
            good.stop_monitor()
    assert good._bindings == {}
    assert good._hook is None
    print("REG_MOUSE_HOOK_ROLLBACK_OK", flush=True)


# ------------------------------------------------------- 4) single instance guard


class _FakeLocalServer:
    def __init__(self, results: list[bool]):
        self.results = list(results)
        self.listen_calls = 0
        self.closed = 0

    def listen(self, name: str) -> bool:
        self.listen_calls += 1
        return self.results.pop(0) if self.results else False

    def close(self) -> None:
        self.closed += 1


def test_single_instance_listen_failure_handling() -> None:
    # Normal first listen succeeds.
    server = _FakeLocalServer([True])
    with patch.object(main_mod, "_notify_existing_instance") as notify:
        assert main_mod._listen_single_instance(server) is None
    notify.assert_not_called()
    assert server.listen_calls == 1

    # Listen failed but activation reached the running instance: no stale cleanup.
    server = _FakeLocalServer([False])
    with (
        patch.object(main_mod, "_notify_existing_instance", return_value=True) as notify,
        patch.object(main_mod.QLocalServer, "removeServer") as remove,
    ):
        assert main_mod._listen_single_instance(server) == 0
    notify.assert_called_once()
    remove.assert_not_called()

    # Stale socket cleaned and retried once; retry succeeds.
    server = _FakeLocalServer([False, True])
    with (
        patch.object(main_mod, "_notify_existing_instance", return_value=False) as notify,
        patch.object(main_mod.QLocalServer, "removeServer") as remove,
    ):
        assert main_mod._listen_single_instance(server) is None
    notify.assert_called_once()
    remove.assert_called_once_with(main_mod.SERVER_NAME)
    assert server.listen_calls == 2
    assert server.closed == 1

    # Retry still fails: notify existing again and return a safe exit code.
    server = _FakeLocalServer([False, False])
    with (
        patch.object(main_mod, "_notify_existing_instance", side_effect=[False, True]) as notify,
        patch.object(main_mod.QLocalServer, "removeServer") as remove,
    ):
        assert main_mod._listen_single_instance(server) == 0
    assert notify.call_count == 2
    remove.assert_called_once_with(main_mod.SERVER_NAME)
    assert server.listen_calls == 2
    assert server.closed == 1
    print("REG_SINGLE_INSTANCE_LISTEN_OK", flush=True)


# ------------------------------------------------------ 5) polish source policy


class _PolicyStub:
    def __init__(self, db: Database, translator: Translator):
        self.db = db
        self.translator = translator
        self.synced = 0
        self.toasts: list[tuple] = []
        self.popup = type("P", (), {"clear_polish_session_cache": lambda self: None})()
        self.window = type(
            "W",
            (),
            {"settings": type("S", (), {"load": lambda self: None})()},
        )()

    def _sync_provider_actions(self):
        self.synced += 1

    def _toast(self, *args):
        self.toasts.append(args)


class _PopupPolicyStub:
    def __init__(self, db: Database, translator: Translator):
        self.db = db
        self.translator = translator
        self._current_captured = None
        self.popup = SimpleNamespace(
            clear_polish_session_cache=lambda: None,
            _mode="translate",
            _captured=None,
            _polish_style="fluent",
        )
        self.window = SimpleNamespace(settings=SimpleNamespace(load=lambda: None))


def _raw_set_legacy(db_path: Path, *, provider: str, polish: str) -> None:
    db = Database(db_path)
    _configure_llms(db)
    db.conn.execute("UPDATE settings SET value = ? WHERE key = 'provider'", (provider,))
    db.conn.execute("UPDATE settings SET value = ? WHERE key = 'polish_provider'", (polish,))
    db.conn.execute("DELETE FROM settings WHERE key = 'polish_provider_explicit'")
    db.conn.execute(
        "DELETE FROM meta WHERE key IN ('polish_follow_cloud_v1', 'polish_provider_explicit_v1')"
    )
    db.conn.commit()
    db.close()


def test_polish_provider_explicit_policy() -> None:
    cases_dir = Path(_TEMP_ROOT) / "policy"
    cases_dir.mkdir(parents=True, exist_ok=True)

    # Legacy default local (provider=openai + polish=local) migrates to auto-follow.
    legacy_cloud = cases_dir / "legacy_cloud.db"
    _raw_set_legacy(legacy_cloud, provider="openai", polish="local")
    db = Database(legacy_cloud)
    assert db.get_setting("polish_provider") == "auto", db.get_setting("polish_provider")
    assert db.get_setting("polish_provider_explicit") == "0"
    tr = Translator(db)
    assert tr.get_polish_target_info()["source"] == "auto"
    assert tr._resolve_llm_target("polish")[3] is False  # old user follows cloud
    db.close()

    # Legacy local with local provider becomes auto-follow; switching source follows.
    legacy_local = cases_dir / "legacy_local.db"
    _raw_set_legacy(legacy_local, provider="local", polish="local")
    db = Database(legacy_local)
    assert db.get_setting("polish_provider") == "auto"
    assert db.get_setting("polish_provider_explicit") == "0"
    tr = Translator(db)
    assert tr._resolve_llm_target("polish")[3] is True
    db.set_setting("provider", "openai")
    assert tr._resolve_llm_target("polish")[3] is False
    db.close()

    # Legacy cloud was never a default, so the migration keeps it as an explicit pin.
    legacy_pin = cases_dir / "legacy_pin.db"
    _raw_set_legacy(legacy_pin, provider="local", polish="cloud")
    db = Database(legacy_pin)
    assert db.get_setting("polish_provider") == "cloud"
    assert db.get_setting("polish_provider_explicit") == "1"
    assert polish_provider_is_explicit(db) is True
    db.close()

    # Runtime explicit pins survive switching translation sources in both directions.
    db = Database(cases_dir / "runtime.db")
    _configure_llms(db)
    tr = Translator(db)
    stub = _PolicyStub(db, tr)

    db.set_setting("provider", "local")
    db.set_setting("polish_provider", "local")
    assert db.get_setting("polish_provider_explicit") == "1"
    assert tr.get_polish_target_info()["source"] == "local"
    AppController.set_translation_provider(stub, "openai", show_feedback=False)
    assert db.get_setting("provider") == "openai"
    assert db.get_setting("polish_provider") == "local"
    assert tr._resolve_llm_target("polish")[3] is True

    db.set_setting("polish_provider", "cloud")
    assert db.get_setting("polish_provider_explicit") == "1"
    AppController.set_translation_provider(stub, "local", show_feedback=False)
    assert db.get_setting("polish_provider") == "cloud"
    assert tr._resolve_llm_target("polish")[3] is False

    # Auto follows the active local or cloud LLM.
    db.set_setting("polish_provider", "auto")
    assert db.get_setting("polish_provider_explicit") == "0"
    db.set_setting("provider", "local")
    assert tr._resolve_llm_target("polish")[3] is True
    AppController.set_translation_provider(stub, "openai", show_feedback=False)
    assert db.get_setting("polish_provider") == "auto"
    assert tr._resolve_llm_target("polish")[3] is False

    # Popup polish source selection records explicit pins for local/cloud and clears it for auto.
    popup_stub = _PopupPolicyStub(db, tr)
    AppController._on_popup_polish_source_selected(popup_stub, "local")
    assert db.get_setting("polish_provider") == "local"
    assert db.get_setting("polish_provider_explicit") == "1"
    AppController._on_popup_polish_source_selected(popup_stub, "auto")
    assert db.get_setting("polish_provider") == "auto"
    assert db.get_setting("polish_provider_explicit") == "0"

    # Settings page: explicit local survives provider change; auto follows both ways;
    # explicit cloud survives switching provider to local.
    page = SettingsPage(db)
    db.set_setting("provider", "local")
    db.set_setting("polish_provider", "local")
    page.load()
    assert page.polish_provider_combo.currentData() == "local"
    page._set_combo_data("openai", page.provider_combo)
    page._provider_changed()
    assert page.polish_provider_combo.currentData() == "local"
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
    assert page.polish_provider_combo.currentData() == "cloud"
    page.close()

    # Legacy implicit local (marker 0) is shown and resolved as auto.
    db.conn.execute("UPDATE settings SET value = 'local' WHERE key = 'polish_provider'")
    db.conn.execute("UPDATE settings SET value = '0' WHERE key = 'polish_provider_explicit'")
    db.conn.commit()
    assert tr.get_polish_target_info()["source"] == "auto"
    page = SettingsPage(db)
    page.load()
    assert page.polish_provider_combo.currentData() == "auto"
    page.close()

    db.close()
    print("REG_POLISH_EXPLICIT_POLICY_OK", flush=True)


def main() -> int:
    app = QApplication.instance() or QApplication([])
    try:
        test_capture_selection_checks_foreground(app)
        test_replace_selection_delays_and_guards_restore(app)
        test_mouse_hook_registration_failure_rolls_back()
        test_single_instance_listen_failure_handling()
        test_polish_provider_explicit_policy()
        print("ALL_REGRESSIONS_OK")
    finally:
        shutil.rmtree(_TEMP_ROOT, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
