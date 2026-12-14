"""Real-desktop smoke test for the OCR region overlay."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ui.screen_capture import ScreenCaptureOverlay


app = QApplication(sys.argv)
overlay = ScreenCaptureOverlay()
captured = {}


def select_region() -> None:
    QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=QPoint(120, 120))
    QTest.mouseMove(overlay, QPoint(620, 420), delay=80)
    QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=QPoint(620, 420))


def on_selected(image) -> None:
    captured["size"] = (image.width(), image.height())
    print("CAPTURE_SIZE", captured["size"], flush=True)
    # QRect's width is right - left + 1, so a 500px drag is 501 pixels.
    print("SCREEN_CAPTURE_OK" if captured["size"] == (501, 301) else "SCREEN_CAPTURE_SIZE_MISMATCH", flush=True)
    app.quit()


overlay.selected.connect(on_selected)
overlay.cancelled.connect(lambda: (print("SCREEN_CAPTURE_CANCELLED", flush=True), app.quit()))
overlay.start()
QTimer.singleShot(350, select_region)
QTimer.singleShot(5000, app.quit)
app.exec()
