from __future__ import annotations

import ctypes
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import win32clipboard
import win32con
import win32gui
from PySide6.QtWidgets import QApplication
from core.selection import capture_selection, force_foreground

user32 = ctypes.windll.user32
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
VK_CONTROL = 0x11
VK_A = 0x41
VK_C = 0x43
KEYEVENTF_KEYUP = 0x0002

app = QApplication(sys.argv)
sample = "Serendipity is the occurrence of happy or beneficial events by chance."
path = Path(__file__).resolve().parent / "artifacts" / "selection_sample.txt"
path.write_text(sample, encoding="utf-8")
process = subprocess.Popen(["notepad.exe", str(path)])
time.sleep(1.5)
hwnd = win32gui.FindWindow("Notepad", None)
force_foreground(hwnd)
time.sleep(0.2)
# Click inside the editor so the caret gets keyboard focus.
x, y = 800, 600
user32.SetCursorPos(x, y)
user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
time.sleep(0.3)
user32.keybd_event(VK_CONTROL, 0, 0, 0)
user32.keybd_event(VK_A, 0, 0, 0)
user32.keybd_event(VK_A, 0, KEYEVENTF_KEYUP, 0)
user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
time.sleep(0.2)
user32.keybd_event(VK_CONTROL, 0, 0, 0)
user32.keybd_event(VK_C, 0, 0, 0)
user32.keybd_event(VK_C, 0, KEYEVENTF_KEYUP, 0)
user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
time.sleep(0.3)
win32clipboard.OpenClipboard()
try:
    print("CLIP", repr(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)))
except Exception as exc:
    print("CLIP_ERR", exc)
finally:
    win32clipboard.CloseClipboard()
captured = capture_selection(preferred_hwnd=hwnd)
print("CAPTURED", repr(captured))
process.terminate()
