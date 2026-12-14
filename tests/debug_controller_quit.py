from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_controller2_")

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
    print("QUIT_DIRECT", flush=True)
    app.quit()


QTimer.singleShot(300, bye)
app.exec()
print("EXEC_END", flush=True)
