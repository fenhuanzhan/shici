from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import win32clipboard
import win32con
import win32gui
from PySide6.QtWidgets import QApplication

from core.selection import _send_ctrl_c, force_foreground

app = QApplication(sys.argv)
process = subprocess.Popen(["notepad.exe"])
time.sleep(1.2)
hwnd = win32gui.FindWindow("Notepad", None)
print("HWND", hwnd, flush=True)
edit = 0


def children(parent):
    result = []
    win32gui.EnumChildWindows(parent, lambda c, _: (result.append(c), True)[1], None)
    return result


print("CHILDREN", [(c, win32gui.GetClassName(c)) for c in children(hwnd)], flush=True)
for child in children(hwnd):
    if win32gui.GetClassName(child) == "Edit":
        edit = child
        break
sample = "Serendipity is the occurrence of happy or beneficial events by chance."
win32gui.SendMessage(edit, win32con.WM_SETTEXT, 0, sample)
win32gui.SendMessage(edit, win32con.EM_SETSEL, 0, -1)
print("FORCE", force_foreground(hwnd), flush=True)
time.sleep(0.4)
_send_ctrl_c()
time.sleep(0.5)
try:
    win32clipboard.OpenClipboard()
    print("CLIP", repr(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)[:200]), flush=True)
    win32clipboard.CloseClipboard()
except Exception as exc:
    print("CLIP_ERR", type(exc).__name__, exc, flush=True)
print("QT", repr(app.clipboard().text()[:200]), flush=True)
process.terminate()
process.wait(timeout=3)
