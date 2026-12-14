from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)
tts = QTextToSpeech()
print("TTS_READY", tts.state(), flush=True)


def bye() -> None:
    print("TIMER_QUIT", flush=True)
    app.quit()


QTimer.singleShot(600, bye)
print("EXEC_BEGIN", flush=True)
code = app.exec()
print("EXEC_END", code, flush=True)
