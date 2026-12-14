from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from core.database import Database
from ui import theme
from ui.icons import logo_pixmap
from ui.mainwindow import MainWindow

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())
db = Database(str(Path(tempfile.mkdtemp()) / "test.db"))
window = MainWindow(db)
window.show()
tray = QSystemTrayIcon(QIcon(logo_pixmap(64)), None)
menu = QMenu()
for text in ("打开拾词", "翻译选中文字", "开始温故", "显示悬浮球", "设置", "退出拾词"):
    menu.addAction(QIcon(logo_pixmap(16)), text)
tray.setContextMenu(menu)
tray.show()
tts = QTextToSpeech(QObject())
print("READY", flush=True)


def bye() -> None:
    print("QUIT", flush=True)
    tray.hide()
    tts.stop()
    app.quit()


QTimer.singleShot(600, bye)
app.exec()
print("END", flush=True)
