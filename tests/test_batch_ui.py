"""Offscreen test for the vocabulary batch-delete UI."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

from core.database import Database
from ui import library as library_module
from ui.mainwindow import MainWindow

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "tests" / "artifacts" / "batch_ui.db"


def main() -> int:
    if DB_PATH.exists():
        DB_PATH.unlink()
    app = QApplication.instance() or QApplication([])
    db = Database(DB_PATH)
    db.clear()
    for word in ("alpha", "beta", "gamma"):
        db.add_or_update_entry(word, f"释义 {word}", kind="word")
    window = MainWindow(db)
    window.show_page("library")
    window.show()
    app.processEvents()
    window.library.refresh()
    app.processEvents()
    window.library._toggle_batch_mode(True)
    rows = list(window.library._row_widgets.values())
    rows[0].check.click()
    rows[1].check.click()
    assert len(window.library._batch_ids) == 2, window.library._batch_ids
    original_ask = library_module.ConfirmDialog.ask
    library_module.ConfirmDialog.ask = staticmethod(lambda *args, **kwargs: True)
    try:
        window.library._delete_selected()
    finally:
        library_module.ConfirmDialog.ask = original_ask
    app.processEvents()
    remaining = db.list_entries(limit=10)
    assert len(remaining) == 1, remaining
    assert not window.library._batch_mode
    window._quitting = True
    window.close()
    db.close()
    print("BATCH_UI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
