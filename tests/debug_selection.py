from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uiautomation as auto
import win32clipboard
import win32con
import win32gui
import win32process
from PySide6.QtWidgets import QApplication
from core.selection import capture_selection, force_foreground, get_window_info

app = QApplication(sys.argv)


def clipboard_text() -> str:
    win32clipboard.OpenClipboard()
    try:
        return win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
    except Exception:
        return ""
    finally:
        win32clipboard.CloseClipboard()


sample = "Serendipity is the occurrence of happy or beneficial events by chance."
path = Path(__file__).resolve().parent / "artifacts" / "selection_sample.txt"
path.write_text(sample, encoding="utf-8")
process = subprocess.Popen(["notepad.exe", str(path)])
time.sleep(1.5)
hwnd = win32gui.FindWindow("Notepad", None)
print("HWND", hwnd, "visible", win32gui.IsWindowVisible(hwnd), "class", win32gui.GetClassName(hwnd))
pid = win32process.GetWindowThreadProcessId(hwnd)[1]
print("PID", pid, "own", os.getpid(), "title", win32gui.GetWindowText(hwnd))
info = get_window_info(hwnd)
print("INFO", info)
print("FOREGROUND_BEFORE", win32gui.GetForegroundWindow())
print("FORCE", force_foreground(hwnd))
time.sleep(0.3)
print("FOREGROUND_AFTER", win32gui.GetForegroundWindow(), "target", hwnd)
control = auto.GetForegroundControl()
print("UI_FOREGROUND", control.Name if control else None)
auto.SendKeys("^a")
time.sleep(0.3)
print("CLIPBOARD_BEFORE", repr(clipboard_text()))
captured = capture_selection(preferred_hwnd=hwnd)
print("CAPTURED", repr(captured))
print("CLIPBOARD_AFTER", repr(clipboard_text()))
process.terminate()
