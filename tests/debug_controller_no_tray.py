from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_controller3_")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app import controller as controller_module
from ui import theme

controller_module.AppController._setup_tray = lambda self: None

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())
controller = controller_module.AppController(app)
controller.db.set_setting("first_run_done", True)
controller.start()
print("STARTED", flush=True)


def bye() -> None:
    print("QUIT_DIRECT", flush=True)
    app.quit()


QTimer.singleShot(400, bye)
app.exec()
print("EXEC_END", flush=True)
