from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uiautomation as auto
import win32gui
from PySide6.QtWidgets import QApplication

from core.selection import force_foreground, get_window_info

app = QApplication(sys.argv)
process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("tk_target.py"))])
time.sleep(1.2)
hwnd = 0
for _ in range(40):
    hwnd = win32gui.FindWindow(None, "ShiciSelectionTest")
    if hwnd:
        break
    time.sleep(0.1)
print("TK_HWND", hwnd, flush=True)
print("FORCE", force_foreground(hwnd), flush=True)
print("FG", hex(win32gui.GetForegroundWindow()), flush=True)
time.sleep(0.5)
auto.SendKeys("^a")
time.sleep(0.2)
auto.SendKeys("^c")
time.sleep(0.5)
clip = app.clipboard()
print("CLIP", repr(clip.text()[:200]), flush=True)
print("FG2", hex(win32gui.GetForegroundWindow()), get_window_info(), flush=True)
process.terminate()
process.wait(timeout=3)
