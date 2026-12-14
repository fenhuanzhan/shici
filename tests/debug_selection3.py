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
from core.selection import capture_selection, force_foreground

app = QApplication(sys.argv)
sample = "Serendipity is the occurrence of happy or beneficial events by chance."
path = Path(__file__).resolve().parent / "artifacts" / "selection_sample.txt"
path.write_text(sample, encoding="utf-8")
process = subprocess.Popen(["notepad.exe", str(path)])
time.sleep(1.5)
hwnd = win32gui.FindWindow("Notepad", None)
children = []
win32gui.EnumChildWindows(hwnd, lambda h, _: (children.append((h, win32gui.GetClassName(h))), True)[1], None)
edit = next(child for child, name in children if name == "Edit")
print("HWND", hwnd, "EDIT", edit)
win32gui.SendMessage(edit, win32con.WM_SETTEXT, 0, sample)
print("SETSEL", win32gui.SendMessage(edit, win32con.EM_SETSEL, 0, -1))
result = win32gui.SendMessage(edit, win32con.WM_COPY, 0, 0)
print("WM_COPY", result)
win32clipboard.OpenClipboard()
try:
    print("CLIP", repr(win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)))
except Exception as exc:
    print("CLIP_ERR", exc)
finally:
    win32clipboard.CloseClipboard()
force_foreground(hwnd)
time.sleep(0.3)
print("FOREGROUND", win32gui.GetForegroundWindow())
captured = capture_selection(preferred_hwnd=hwnd)
print("CAPTURED", repr(captured))
process.terminate()
