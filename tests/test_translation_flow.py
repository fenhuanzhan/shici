from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_flow_")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from core.selection import CapturedSelection
from ui import theme

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())
controller = AppController(app)
controller.db.set_setting("auto_save", True)
controller.db.set_setting("first_run_done", True)

captured = CapturedSelection(
    text="serendipity",
    context="It was pure serendipity that the two researchers met at the conference.",
    source_app="Test Reader",
    source_title="paper.pdf",
    hwnd=0,
    method="test",
)
controller._start_translation(captured)
started = time.time()


def poll() -> None:
    if controller._current_result is not None:
        entries = controller.db.list_entries(limit=10)
        print("RESULT", controller._current_result.provider, flush=True)
        print("TRANSLATION", controller._current_result.translation[:100], flush=True)
        print("PHONETIC", controller._current_result.phonetic, flush=True)
        print("ENTRIES", len(entries), flush=True)
        print("POPUP_VISIBLE", controller.popup.isVisible(), flush=True)
        print("ELAPSED", round(time.time() - started, 2), flush=True)
        QTimer.singleShot(200, controller.quit)
        return
    if time.time() - started > 20:
        print("TIMEOUT", flush=True)
        QTimer.singleShot(200, controller.quit)
        return
    QTimer.singleShot(150, poll)


QTimer.singleShot(100, poll)
app.exec()
print("FLOW_END", flush=True)
controller.shutdown()
print("SHUTDOWN_END", flush=True)
