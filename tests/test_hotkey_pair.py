"""Verify two independent GlobalHotkey instances and their message routing."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.hotkey import WM_HOTKEY, GlobalHotkey

app = QApplication([])
one = GlobalHotkey("Alt+Q")
two = GlobalHotkey("Alt+O")
counts = {"one": 0, "two": 0}


def hit_one() -> None:
    counts["one"] += 1


def hit_two() -> None:
    counts["two"] += 1


one.activated.connect(hit_one)
two.activated.connect(hit_two)
print("REGISTERED", one.registered, two.registered, flush=True)
QTimer.singleShot(
    200,
    lambda: ctypes.windll.user32.PostMessageW(int(one._host.winId()), WM_HOTKEY, one._hotkey_id, 0),
)
QTimer.singleShot(
    420,
    lambda: ctypes.windll.user32.PostMessageW(int(two._host.winId()), WM_HOTKEY, two._hotkey_id, 0),
)
QTimer.singleShot(1200, app.quit)
app.exec()
ok = counts == {"one": 1, "two": 1}
print("COUNTS", counts, flush=True)
print("HOTKEY_PAIR_OK" if ok else "HOTKEY_PAIR_FAIL", flush=True)
one.close()
two.close()
