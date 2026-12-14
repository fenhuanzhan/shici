from __future__ import annotations

import ctypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.hotkey import GlobalHotkey

user32 = ctypes.windll.user32
WM_HOTKEY = 0x0312

app = QApplication(sys.argv)
hotkey = GlobalHotkey("Alt+Q")
print("HOTKEY_REGISTERED", hotkey.registered)


def post_hotkey() -> None:
    hwnd = int(hotkey._host.winId())
    ok = user32.PostMessageW(hwnd, WM_HOTKEY, hotkey._hotkey_id, 0)
    print("POSTED", hwnd, ok)


hotkey.activated.connect(lambda: (print("HOTKEY_ACTIVATED"), app.quit()))
QTimer.singleShot(500, post_hotkey)
QTimer.singleShot(2500, app.quit)
app.exec()
hotkey.close()
print("HOTKEY_DONE")
