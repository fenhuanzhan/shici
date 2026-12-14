from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_controller4_")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from ui import theme

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())
controller = AppController(app)
controller.db.set_setting("first_run_done", True)
controller.start()
print("STARTED", flush=True)


def bye() -> None:
    print("CONTROLLER_QUIT", flush=True)
    controller.quit()


QTimer.singleShot(500, bye)
QTimer.singleShot(4000, lambda: (print("FORCE_EXIT", flush=True), app.exit(9)))
app.exec()
print("EXEC_END", flush=True)
controller.shutdown()
print("SHUTDOWN_END", flush=True)
