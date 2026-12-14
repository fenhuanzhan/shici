"""Real-desktop end-to-end OCR: visible English label -> overlay -> read -> translate."""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_ocr_live_")

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from app.controller import AppController
from ui import theme

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())

label = QLabel("Serendipity is the occurrence of events by chance in a happy way.")
label.setFont(QFont("Georgia", 26))
label.setStyleSheet("background: white; color: #111; padding: 24px;")
label.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
label.setGeometry(120, 120, 1100, 140)
label.show()

controller = AppController(app)
controller.window.hide()
controller.start_ocr_capture()


def drag() -> None:
    overlay = controller._overlay
    if overlay is None:
        print("NO_OVERLAY", flush=True)
        app.quit()
        return
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(125, 125))
    QTest.mouseMove(overlay, QPoint(1190, 250), delay=120)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(1190, 250))


QTimer.singleShot(800, drag)

deadline = time.monotonic() + 30
while time.monotonic() < deadline:
    app.processEvents()
    if controller._current_result is not None:
        break
    time.sleep(0.05)

result = controller._current_result
if result is None:
    print("OCR_CONTROLLER_FAIL", flush=True)
else:
    print("OCR_CONTROLLER_OK", flush=True)
    print("PROVIDER", result.provider, flush=True)
    print("SOURCE", result.source.replace("\n", " | ")[:180], flush=True)
    print("TRANSLATION", result.translation.replace("\n", " | ")[:180], flush=True)

label.close()
controller.window.hide()
controller.shutdown()
app.quit()
