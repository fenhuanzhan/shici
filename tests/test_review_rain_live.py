"""Live desktop smoke: falling review words open their answer card and can be rated."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_review_rain_")

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from core.database import iso
from ui import theme

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(theme.stylesheet())

controller = AppController(app)
now = datetime.now(timezone.utc)
for word in ("serendipity", "robustness", "ablation study"):
    entry, _, _ = controller.db.add_or_update_entry(
        word, f"释义 {word}", kind="word" if " " not in word else "phrase",
        context=f"Context for {word}.", source_app="Test", source_title="test.txt",
    )
    controller.db.conn.execute(
        "UPDATE entries SET due_at = ? WHERE id = ?",
        (iso(now - timedelta(hours=1)), int(entry["id"])),
    )
controller.db.conn.commit()

controller.start()
controller.start_review_session()
QTest.qWait(800)
print("RAIN_COUNT", controller.review_rain.count(), flush=True)
bubbles = list(controller.review_rain._bubbles.values())
assert bubbles, "no review bubbles"
bubble = bubbles[0]
QTest.mouseClick(bubble, Qt.MouseButton.LeftButton)
QTest.qWait(350)
print("POPUP_VISIBLE", controller.review_popup.isVisible(), flush=True)
print("ANSWER_VISIBLE", controller.review_popup.answer_box.isVisible(), flush=True)
assert controller.review_popup.isVisible()
assert controller.review_popup.answer_box.isVisible()
controller.review_popup._rate("know")
QTest.qWait(250)
print("RAIN_AFTER_RATE", controller.review_rain.count(), flush=True)
assert controller.review_rain.count() == 2
controller.quit()
app.processEvents()
controller.shutdown()
print("REVIEW_RAIN_OK")
