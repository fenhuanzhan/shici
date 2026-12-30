"""Tests for hotkey conflict prevention: presets, risk hints, disabling, pausing, and app exclusions."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_hk_conflict_")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from app.controller import AppController
from core.database import Database
from core.hotkey import (
    GlobalHotkey,
    is_conflict_prone_hotkey,
    is_process_excluded,
    parse_excluded_apps,
)
from core.selection import WindowInfo
from ui import theme
from ui.settings import SettingsPage


def test_pure_helpers() -> None:
    parsed = parse_excluded_apps("Code.exe, photoshop.exe；acad.exe\nCODE.EXE; C:\\Apps\\blender.exe")
    assert parsed == ["code.exe", "photoshop.exe", "acad.exe", "blender.exe"], parsed

    assert is_process_excluded("C:\\Program Files\\Microsoft VS Code\\Code.exe", parsed) is True
    assert is_process_excluded("code.exe", ["code"]) is True
    assert is_process_excluded("code", ["code.exe"]) is True
    assert is_process_excluded("msedge.exe", parsed) is False
    assert is_process_excluded("", parsed) is False

    assert is_conflict_prone_hotkey("Alt+Q") is True
    assert is_conflict_prone_hotkey("Ctrl+E") is True
    assert is_conflict_prone_hotkey("Shift+A") is True
    assert is_conflict_prone_hotkey("Ctrl+Alt+Shift+Q") is False
    assert is_conflict_prone_hotkey("Alt+Shift+Q") is False
    assert is_conflict_prone_hotkey("Alt+MouseRight") is False
    assert is_conflict_prone_hotkey("MouseX1") is False
    assert is_conflict_prone_hotkey("F9") is False
    assert is_conflict_prone_hotkey("") is False
    print("HK_PURE_HELPERS_OK")


def test_empty_global_hotkey(app: QApplication) -> None:
    failures: list[str] = []
    hk = GlobalHotkey("")
    hk.registration_failed.connect(failures.append)
    try:
        assert hk.sequence == ""
        assert hk.registered is False
        assert failures == []
        assert hk.resume() is True
        assert hk.registered is False

        assert hk.set_sequence("Ctrl+Alt+Shift+F12") in (True, False)
        assert hk.set_sequence("") is True
        assert hk.sequence == ""
        assert hk.registered is False
        assert failures == []
    finally:
        hk.close()
    print("HK_EMPTY_DISABLE_OK")


def test_settings_presets_hints_and_exclusions(app: QApplication) -> None:
    db_path = Path(tempfile.mkdtemp(prefix="shici_hk_set_")) / "test.db"
    db = Database(db_path)
    page = SettingsPage(db)
    try:
        page.load()
        assert "单修饰键" in page.hotkey_conflict_hint.text()

        safe_idx = page.hotkey_preset_combo.findData("safe")
        assert safe_idx > 0
        page._hotkey_preset_selected(safe_idx)
        assert page.hotkey_edit.sequence() == "Ctrl+Alt+Shift+Q"
        assert page.polish_hotkey_edit.sequence() == "Ctrl+Alt+Shift+E"
        assert page.ocr_hotkey_edit.sequence() == "Ctrl+Alt+Shift+O"
        assert "冲突风险低" in page.hotkey_conflict_hint.text()

        mouse_idx = page.hotkey_preset_combo.findData("mouse")
        page._hotkey_preset_selected(mouse_idx)
        assert page.hotkey_edit.sequence() == "Alt+MouseRight"
        assert page.polish_hotkey_edit.sequence() == "MouseX1"
        assert page.ocr_hotkey_edit.sequence() == "MouseX2"
        assert "冲突风险低" in page.hotkey_conflict_hint.text()

        # Clearing a single shortcut disables it and passes save validation
        page._clear_hotkey_edit(page.polish_hotkey_edit)
        assert page.polish_hotkey_edit.sequence() == ""
        page.excluded_apps_edit.setText("Code.exe, photoshop.exe，CODE.EXE")
        assert page.save(show_message=False) is True
        assert db.get_setting("polish_hotkey") == ""
        assert db.get_setting("hotkey_excluded_apps") == "code.exe, photoshop.exe"

        # Clearing all three disables all and shows disabled hint
        page._clear_hotkey_edit(page.hotkey_edit)
        page._clear_hotkey_edit(page.ocr_hotkey_edit)
        assert "已停用" in page.hotkey_conflict_hint.text()
        assert page.save(show_message=False) is True
        assert db.get_setting("hotkey") == ""
        assert db.get_setting("ocr_hotkey") == ""
    finally:
        page.deleteLater()
        db.close()
    print("HK_SETTINGS_UI_OK")


class _StubHotkey:
    def __init__(self, seq: str) -> None:
        self.sequence = seq
        self.registered = bool(seq)
        self.suspended_calls = 0
        self.resumed_calls = 0

    def suspend(self) -> None:
        self.suspended_calls += 1
        self.registered = False

    def resume(self) -> bool:
        if not self.sequence:
            return True
        self.resumed_calls += 1
        self.registered = True
        return True

    def set_sequence(self, seq: str) -> bool:
        self.sequence = seq
        self.registered = bool(seq)
        return True

    def close(self) -> None:
        self.registered = False


def test_controller_auto_exclude_and_pause(app: QApplication) -> None:
    db_path = Path(tempfile.mkdtemp(prefix="shici_hk_ctrl_")) / "test.db"
    db = Database(db_path)
    db.set_setting("hotkey_excluded_apps", "code.exe")
    with patch("app.controller.Database", return_value=db):
        ctrl = AppController(app)
    try:
        ctrl.hotkey = _StubHotkey("Ctrl+Alt+Shift+Q")
        ctrl.polish_hotkey = _StubHotkey("")
        ctrl.ocr_hotkey = _StubHotkey("Ctrl+Alt+Shift+O")

        # Switch foreground to excluded VS Code -> auto-suspend
        vscode = WindowInfo(hwnd=1001, pid=99999, process_name="C:\\VSCode\\Code.exe", title="app.py")
        with patch("app.controller.get_window_info", return_value=vscode), patch(
            "app.controller.is_own_window", return_value=False
        ), patch("app.controller.is_system_shell_window", return_value=False):
            ctrl._remember_foreground()
        assert ctrl._hotkeys_app_excluded is True
        assert ctrl._last_foreign_exe == "code.exe"
        assert ctrl.hotkey.registered is False
        assert ctrl.ocr_hotkey.registered is False

        # Switch foreground back to Edge -> auto-resume (empty polish stays unregistered)
        edge = WindowInfo(hwnd=1002, pid=99998, process_name="C:\\Edge\\msedge.exe", title="paper.pdf")
        with patch("app.controller.get_window_info", return_value=edge), patch(
            "app.controller.is_own_window", return_value=False
        ), patch("app.controller.is_system_shell_window", return_value=False):
            ctrl._remember_foreground()
        assert ctrl._hotkeys_app_excluded is False
        assert ctrl.hotkey.registered is True
        assert ctrl.ocr_hotkey.registered is True
        assert ctrl.polish_hotkey.registered is False

        # Global pause overrides foreground switches
        ctrl.set_hotkeys_paused(True, persist=True, show_feedback=False)
        assert db.get_bool("hotkeys_paused", False) is True
        assert ctrl.hotkey.registered is False
        assert ctrl.ocr_hotkey.registered is False

        # Resume restores active non-empty shortcuts
        ctrl.set_hotkeys_paused(False, persist=True, show_feedback=False)
        assert db.get_bool("hotkeys_paused", False) is False
        assert ctrl.hotkey.registered is True
        assert ctrl.ocr_hotkey.registered is True

        # Tray menu toggle excludes current foreground exe (msedge.exe)
        ctrl.toggle_exclude_last_app()
        assert is_process_excluded("msedge.exe", ctrl._excluded_apps) is True
        assert ctrl.hotkey.registered is False
        assert "msedge.exe" in db.get_setting("hotkey_excluded_apps", "")

        # Toggling again removes msedge.exe and restores shortcuts
        ctrl.toggle_exclude_last_app()
        assert is_process_excluded("msedge.exe", ctrl._excluded_apps) is False
        assert ctrl.hotkey.registered is True

        # Tray menu labels update accurately
        ctrl._update_tray_conflict_actions()
        assert "msedge.exe" in ctrl._exclude_current_app_action.text()
        assert "暂停" in ctrl._exclude_current_app_action.text()
    finally:
        ctrl.quit()
        app.processEvents()
        ctrl.shutdown()
        db.close()
    print("HK_CONTROLLER_AUTO_PAUSE_OK")


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())
    test_pure_helpers()
    test_empty_global_hotkey(app)
    test_settings_presets_hints_and_exclusions(app)
    test_controller_auto_exclude_and_pause(app)
    print("HOTKEY_CONFLICTS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
