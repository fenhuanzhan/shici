from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

app = QApplication(sys.argv)
print("TRAY_AVAILABLE", QSystemTrayIcon.isSystemTrayAvailable(), flush=True)
tray = QSystemTrayIcon(QIcon(), None)
tray.show()
print("TRAY_VISIBLE", tray.isVisible(), flush=True)


def bye() -> None:
    print("TIMER_QUIT", flush=True)
    app.quit()


QTimer.singleShot(600, bye)
print("EXEC_BEGIN", flush=True)
code = app.exec()
print("EXEC_END", code, flush=True)
