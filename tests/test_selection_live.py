from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import win32gui
import uiautomation as auto
from PySide6.QtWidgets import QApplication
from core.selection import capture_selection, force_foreground

app = QApplication(sys.argv)

sample = (
    "Serendipity is the occurrence of happy or beneficial events by chance. "
    "The researchers described the discovery as pure serendipity."
)
path = Path(__file__).resolve().parent / "artifacts" / "selection_sample.txt"
path.parent.mkdir(exist_ok=True)
path.write_text(sample, encoding="utf-8")
process = subprocess.Popen(["notepad.exe", str(path)])
time.sleep(1.5)

hwnd = 0
for _ in range(30):
    hwnd = win32gui.FindWindow("Notepad", None)
    if hwnd:
        break
    time.sleep(0.1)
print("NOTEPAD_HWND", hwnd)
if not hwnd:
    process.terminate()
    raise SystemExit(1)
force_foreground(hwnd)
time.sleep(0.3)
auto.SendKeys("^a")
time.sleep(0.3)
try:
    captured = capture_selection(preferred_hwnd=hwnd)
    print("CAPTURED_METHOD", captured.method)
    print("CAPTURED_APP", captured.app_name)
    print("CAPTURED_TEXT", repr(captured.text[:160]))
    print("CAPTURED_CONTEXT", repr(captured.context[:80]))
finally:
    process.terminate()
