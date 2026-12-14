from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.hotkey import GlobalHotkey

app = QApplication(sys.argv)
hotkey = GlobalHotkey("Alt+Q")
print("HOTKEY", hotkey.registered, flush=True)


def bye() -> None:
    print("TIMER_QUIT", flush=True)
    hotkey.close()
    app.quit()


QTimer.singleShot(600, bye)
print("EXEC_BEGIN", flush=True)
code = app.exec()
print("EXEC_END", code, flush=True)
