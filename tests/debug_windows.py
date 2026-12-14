from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import win32gui
from PySide6.QtWidgets import QApplication

from core.selection import force_foreground, get_window_info

app = QApplication(sys.argv)


def enum_windows() -> None:
    rows = []

    def cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            cls = win32gui.GetClassName(hwnd)
            if title:
                rows.append((hwnd, cls, title[:80]))
        return True

    win32gui.EnumWindows(cb, None)
    for row in rows:
        print(row)


enum_windows()
hwnd = int(sys.argv[1]) if len(sys.argv) > 1 else win32gui.FindWindow("Notepad", None)
print("TARGET", hwnd)
print("BEFORE", hex(win32gui.GetForegroundWindow()), get_window_info(hwnd))
print("FORCE", force_foreground(hwnd))
time.sleep(0.5)
print("AFTER", hex(win32gui.GetForegroundWindow()), get_window_info(win32gui.GetForegroundWindow()))
