from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_controller_")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from ui import theme

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())
print("BEFORE_CONTROLLER", flush=True)
controller = AppController(app)
print("AFTER_CONTROLLER", flush=True)
controller.start()
print("CONTROLLER_STARTED", flush=True)
print("HOTKEY", controller.hotkey.registered if controller.hotkey else None, flush=True)
print("MOUSE_HOOK", controller.mouse_hook is not None, flush=True)
print("ORB_VISIBLE", controller.orb.isVisible(), flush=True)
print("TRAY", controller.tray is not None, flush=True)


def finish() -> None:
    print("FINISH_BEGIN", flush=True)
    controller.quit()


QTimer.singleShot(1200, finish)
app.exec()
print("CONTROLLER_OK", flush=True)
controller.shutdown()
print("SHUTDOWN_OK", flush=True)
