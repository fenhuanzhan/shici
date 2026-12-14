from __future__ import annotations

import ctypes
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import win32clipboard
import win32gui
from PySide6.QtWidgets import QApplication

from core.selection import _send_ctrl_c, force_foreground

app = QApplication(sys.argv)
process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("tk_target.py"))])
time.sleep(1.5)
hwnd = win32gui.FindWindow(None, "ShiciSelectionTest")
print("HWND", hwnd, flush=True)
print("FORCE", force_foreground(hwnd), flush=True)
time.sleep(0.6)
_send_ctrl_c()
time.sleep(0.5)
try:
    win32clipboard.OpenClipboard()
    print("CLIP_WIN32", repr(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)[:200]), flush=True)
    win32clipboard.CloseClipboard()
except Exception as exc:
    print("CLIP_ERR", type(exc).__name__, exc, flush=True)
print("QTCLIP", repr(app.clipboard().text()[:200]), flush=True)
process.terminate()
process.wait(timeout=3)
