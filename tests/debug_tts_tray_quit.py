from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

app = QApplication(sys.argv)
tts = QTextToSpeech()
tray = QSystemTrayIcon(QIcon(), None)
tray.show()
print("READY", flush=True)


def bye() -> None:
    print("QUIT", flush=True)
    app.quit()


QTimer.singleShot(800, bye)
app.exec()
print("END", flush=True)
