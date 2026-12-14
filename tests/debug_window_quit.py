from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.database import Database
from ui import theme
from ui.mainwindow import MainWindow

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())
db = Database(str(Path(tempfile.mkdtemp()) / "test.db"))
window = MainWindow(db)
window.show()
print("WINDOW_SHOWN", flush=True)


def bye() -> None:
    print("QUIT", flush=True)
    app.quit()


QTimer.singleShot(600, bye)
app.exec()
print("END", flush=True)
