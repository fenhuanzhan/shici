"""Capture 1.3.0 states: maximized chrome, batch bar and review rain."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from capture_ui import DB_PATH, OUT, seed
from core.database import Database
from ui import theme
from ui.floating import ReviewRain
from ui.mainwindow import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())
    db = Database(str(DB_PATH))
    seed(db)
    w = MainWindow(db)
    w.show()
    QTest.qWait(450)

    w.showMaximized()
    QTest.qWait(550)
    print("PRE", w.isMaximized(), w.windowState(), w.shell.property("chromeMaximized"))
    w._sync_max_style()
    print("MAX", w.isMaximized(), w.shell.property("chromeMaximized"))  # "true" expected
    w.grab().save(str(OUT / "11_maximized.png"))

    w.showNormal()
    QTest.qWait(350)
    w.show_page("library")
    QTest.qWait(300)
    w.library._toggle_batch_mode(True)
    for row in list(w.library._row_widgets.values())[:2]:
        row.check.click()
    QTest.qWait(300)
    w.grab().save(str(OUT / "12_batch.png"))
    w.library._toggle_batch_mode(False)

    w.hide()
    rain = ReviewRain()
    rain.show_entries(db.list_entries(limit=5))
    QTest.qWait(1600)
    QGuiApplication.primaryScreen().grabWindow(0).save(str(OUT / "13_review_rain.png"))
    print("RAIN", rain.count())
    rain.clear()
    QTest.qWait(200)

    w._quitting = True
    w.close()
    db.close()
    app.quit()
    print("V13_SHOTS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
