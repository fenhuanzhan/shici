from __future__ import annotations

import ctypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.hotkey import GlobalHotkey

user32 = ctypes.windll.user32
VK_MENU = 0x12
VK_Q = 0x51
KEYEVENTF_KEYUP = 0x0002


def press_alt_q() -> None:
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.keybd_event(VK_Q, 0, 0, 0)
    user32.keybd_event(VK_Q, 0, KEYEVENTF_KEYUP, 0)
    user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)


app = QApplication(sys.argv)
hotkey = GlobalHotkey("Alt+Q")


def activated() -> None:
    print("HOTKEY_ACTIVATED")
    app.quit()


hotkey.activated.connect(activated)
hotkey.registration_failed.connect(lambda message: print("HOTKEY_FAILED", message))
print("HOTKEY_REGISTERED", hotkey.registered)
QTimer.singleShot(600, press_alt_q)
QTimer.singleShot(3500, app.quit)
app.exec()
hotkey.close()
print("HOTKEY_DONE")
