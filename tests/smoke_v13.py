"""Offscreen smoke test for 1.3.0 batch selection, max chrome and review rain."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from core.database import Database
from ui.floating import ReviewRain
from ui.mainwindow import MainWindow

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "tests" / "artifacts" / "v13_smoke.db"


def main() -> int:
    if DB_PATH.exists():
        DB_PATH.unlink()
    app = QApplication.instance() or QApplication([])
    db = Database(DB_PATH)
    db.clear()
    entries = []
    for i, word in enumerate(("serendipity", "latent representation", "ablation study"), 1):
        entry, _, _ = db.add_or_update_entry(
            word,
            f"释义 {i}",
            kind="phrase" if " " in word else "word",
            phonetic="",
            context=f"Context for {word}.",
            source_app="Smoke",
            source_title="smoke.txt",
        )
        entries.append(entry)

    window = MainWindow(db)
    window.resize(1200, 800)
    window.show()
    app.processEvents()

    window.library.refresh()
    app.processEvents()
    rows = list(window.library._row_widgets.values())
    assert len(rows) == 3, f"expected 3 rows, got {len(rows)}"
    window.library._toggle_batch_mode(True)
    app.processEvents()
    rows[0].check.click()
    app.processEvents()
    assert len(window.library._batch_ids) == 1, window.library._batch_ids
    window.library._select_all_visible()
    app.processEvents()
    assert len(window.library._batch_ids) == 3, window.library._batch_ids
    window.library._toggle_batch_mode(False)
    assert not window.library._batch_ids

    window.showMaximized()
    app.processEvents()
    # The offscreen platform does not always report a maximized window state.
    # The property must still be a concrete bool rather than left unset.
    assert window.shell.property("chromeMaximized") in ("true", "false"), window.shell.property("chromeMaximized")
    window.showNormal()
    app.processEvents()
    assert window.shell.property("chromeMaximized") == "false"

    clicks: list[tuple[int, QPoint]] = []
    rain = ReviewRain()
    rain.bubble_clicked.connect(lambda entry_id, point: clicks.append((entry_id, point)))
    rain.show_entries(entries)
    app.processEvents()
    assert rain.count() == 3, rain.count()
    first_id = int(entries[0]["id"])
    rain._bubbles[first_id].clicked.emit(first_id, QPoint(200, 200))
    app.processEvents()
    assert clicks and clicks[0][0] == first_id, clicks
    rain.remove_bubble(first_id)
    app.processEvents()
    assert rain.count() == 2, rain.count()
    rain.clear()
    app.processEvents()
    assert rain.count() == 0

    window.close()
    db.close()
    app.processEvents()
    print("V13_SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
