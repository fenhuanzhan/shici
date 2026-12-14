from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uiautomation as auto
import win32gui
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from core.selection import force_foreground
from ui import theme

APPDATA = tempfile.mkdtemp(prefix="shici_pipeline_")
import os

os.environ["APPDATA"] = APPDATA

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())
controller = AppController(app)
controller.db.set_setting("auto_save", True)
controller.db.set_setting("first_run_done", True)

sample = "Serendipity is the occurrence of happy or beneficial events by chance."
path = Path(__file__).resolve().parent / "artifacts" / "pipeline_sample.txt"
path.parent.mkdir(exist_ok=True)
path.write_text(sample, encoding="utf-8")
process = subprocess.Popen(["notepad.exe", str(path)])
time.sleep(1.2)

hwnd = 0
for _ in range(30):
    hwnd = win32gui.FindWindow("Notepad", None)
    if hwnd:
        break
    time.sleep(0.1)
print("NOTEPAD", hwnd, flush=True)
force_foreground(hwnd)
time.sleep(0.25)
auto.SendKeys("^a")
time.sleep(0.25)

started = time.time()
controller.translate_selection(preferred_hwnd=hwnd)
print("TRANSLATE_STARTED", flush=True)

state = {"done": False}


def poll() -> None:
    if controller._current_result is not None:
        state["done"] = True
        result = controller._current_result
        entries = controller.db.list_entries(limit=10)
        print("RESULT", result.provider, result.kind, result.translation[:100], flush=True)
        print("ENTRIES", len(entries), flush=True)
        if entries:
            print("ENTRY_TEXT", entries[0]["text"][:80], flush=True)
        print("POPUP", controller.popup.isVisible(), flush=True)
        print("ELAPSED", round(time.time() - started, 2), flush=True)
        QTimer.singleShot(200, finish)
        return
    if time.time() - started > 20:
        print("TIMEOUT", flush=True)
        QTimer.singleShot(200, finish)
        return
    QTimer.singleShot(200, poll)


def finish() -> None:
    process.terminate()
    controller.quit()


QTimer.singleShot(200, poll)
app.exec()
print("PIPELINE_END", flush=True)
controller.shutdown()
print("SHUTDOWN_END", flush=True)
