"""Headless settings page: load, save and duplicate-hotkey validation."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_settings_")

from PySide6.QtWidgets import QApplication

from core.database import Database
from core.hotkey import parse_hotkey
from ui import theme
from ui.dialog import InfoDialog
from ui.settings import SettingsPage

app = QApplication([])
app.setStyleSheet(theme.stylesheet())
db = Database()
page = SettingsPage(db)
page.load()

assert page.ocr_hotkey_edit.text() == "Alt+O"
assert page.offline_switch.isChecked() is True
assert page.dict_status.text().startswith("内置 FreeDict")

page.ocr_hotkey_edit.setText("Ctrl+Alt+O")
page.offline_switch.setChecked(False)
assert page.save(show_message=False) is True
assert db.get_setting("ocr_hotkey") == "Ctrl+Alt+O"
assert db.get_bool("offline_dict") is False
assert parse_hotkey("Ctrl+Alt+O") == (0x0002 | 0x0001, ord("O"))

warnings: list[str] = []
original = InfoDialog.show_message
InfoDialog.show_message = lambda parent, title, text: warnings.append(text)  # type: ignore[assignment]
try:
    page.hotkey_edit.setText("Alt+Q")
    page.ocr_hotkey_edit.setText("alt+q")
    assert page.save(show_message=False) is False
finally:
    InfoDialog.show_message = original  # type: ignore[assignment]

assert warnings and "不同的快捷键" in warnings[-1]
print("SETTINGS_OK", flush=True)
db.close()
app.quit()
