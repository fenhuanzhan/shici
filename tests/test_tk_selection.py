from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uiautomation as auto
import win32gui
from PySide6.QtWidgets import QApplication

from core.selection import capture_selection, force_foreground, get_window_info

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
print("INFO", get_window_info(hwnd), flush=True)
print("FORCE", force_foreground(hwnd), flush=True)
time.sleep(0.4)
auto.SendKeys("^a")
time.sleep(0.3)
captured = capture_selection(preferred_hwnd=hwnd)
print("METHOD", captured.method, flush=True)
print("APP", captured.app_name, flush=True)
print("TEXT", repr(captured.text[:120]), flush=True)
process.terminate()
process.wait(timeout=3)
