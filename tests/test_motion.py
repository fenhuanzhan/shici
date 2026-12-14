"""Verification for page-transition snapshots, sidebar indicator, reduced motion, particles, and dialogs."""

from __future__ import annotations

import gc
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_motion_")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from core.database import Database, iso
from ui import theme
from ui.animation import set_reduced_motion
from ui.dialog import ConfirmDialog, InfoDialog
from ui.mainwindow import MainWindow
from ui.widgets import _TransitionOverlay


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())

    db_path = Path(os.environ["APPDATA"]) / "Shici" / "motion_test.db"
    db = Database(db_path)
    w = MainWindow(db)
    w.show()
    QTest.qWait(300)

    # a) Snapshot overlay page transition & zero QGraphicsOpacityEffect on pages
    w.show_page("library")
    assert w.stack.currentIndex() == 1
    assert w.stack.findChildren(_TransitionOverlay), "expected active transition overlay"
    QTest.qWait(450)
    assert not w.stack.findChildren(_TransitionOverlay), "overlay should be cleaned up after transition"
    assert all(w.stack.widget(i).graphicsEffect() is None for i in range(4))

    # b) Rapid page switching settles cleanly on last page
    for key in ("today", "review", "settings", "library"):
        w.show_page(key)
        QTest.qWait(30)
    assert w.stack.currentIndex() == 1
    QTest.qWait(450)
    assert not w.stack.findChildren(_TransitionOverlay), "no leftover overlay after rapid switching"

    # c) Sidebar indicator tracks active button geometry
    assert w.sidebar.indicator.geometry() == w.sidebar.library_button.geometry()

    # d) Reduced motion skips transition overlay immediately
    set_reduced_motion(True)
    try:
        w.show_page("today")
        assert w.stack.currentIndex() == 0
        assert not w.stack.findChildren(_TransitionOverlay), "reduced motion should skip transition overlay"
    finally:
        set_reduced_motion(False)

    # e) Particle step uses region-scoped update() only
    calls: list[tuple] = []
    orig_update = w.particles.update

    def _recorded_update(*args) -> None:
        calls.append(args)
        orig_update(*args)

    w.particles.update = _recorded_update  # type: ignore[method-assign]
    try:
        w.particles._step()
    finally:
        w.particles.update = orig_update  # type: ignore[method-assign]
    assert any(len(args) > 0 for args in calls), "expected region-scoped particle update call"
    assert not any(len(args) == 0 for args in calls), "unexpected full-widget update() call in particle step"

    # f) Dialog enter/exit animation preserves exec() result
    d = InfoDialog(w, "t", "m")
    QTimer.singleShot(350, d.accept)
    assert d.exec() == QDialog.DialogCode.Accepted

    # g) Review stack transitions synchronously on open_ui_review()
    now = datetime.now(timezone.utc)
    entry, _, _ = db.add_or_update_entry(
        "serendipity",
        "意外发现美好事物的能力",
        kind="word",
        context="It was pure serendipity.",
        source_app="Test",
        source_title="doc.pdf",
    )
    db.conn.execute(
        "UPDATE entries SET due_at = ? WHERE id = ?",
        (iso(now - timedelta(hours=2)), int(entry["id"])),
    )
    db.conn.commit()
    w.open_ui_review()
    assert w.review.stack.currentIndex() == 1
    QTest.qWait(300)

    # h) Real batch delete with live ConfirmDialog enter/exit animations (no mocking)
    db.clear()
    ids_by_text: dict[str, int] = {}
    for word in ("alpha", "beta", "gamma", "delta"):
        row_entry, _, _ = db.add_or_update_entry(
            word,
            f"释义 {word}",
            kind="word",
            context=f"Example for {word}.",
            source_app="Test",
            source_title="doc.pdf",
        )
        ids_by_text[word] = int(row_entry["id"])
    w.show_page("library")
    QTest.qWait(350)
    lib = w.library
    assert len(lib._row_widgets) == 4
    lib.batch_button.click()
    QTest.qWait(260)
    assert lib.detail_stack.currentWidget() is lib.batch_summary_page
    for target_word in ("alpha", "gamma"):
        row = lib._row_widgets[ids_by_text[target_word]]
        QTest.mouseClick(row, Qt.MouseButton.LeftButton)
        QTest.qWait(50)
    assert lib._batch_ids == {ids_by_text["alpha"], ids_by_text["gamma"]}
    assert "alpha" in lib.batch_summary_body.text()
    assert "gamma" in lib.batch_summary_body.text()

    def _accept_confirm() -> None:
        for tl in app.topLevelWidgets():
            if isinstance(tl, ConfirmDialog) and tl.isVisible():
                tl.accept()

    QTimer.singleShot(350, _accept_confirm)
    lib.batch_summary_delete.click()
    gc.collect()
    QTest.qWait(500)
    gc.collect()
    assert {e["text"] for e in db.list_entries()} == {"beta", "delta"}
    assert len(lib._row_widgets) == 2

    # Verify _delete() guard in batch mode deletes ONLY checked batch items (not unrelated detail)
    lib.batch_button.click()
    QTest.qWait(260)
    beta_row = lib._row_widgets[ids_by_text["beta"]]
    QTest.mouseClick(beta_row, Qt.MouseButton.LeftButton)
    QTest.qWait(50)
    QTimer.singleShot(350, _accept_confirm)
    lib._delete()
    gc.collect()
    QTest.qWait(500)
    gc.collect()
    assert {e["text"] for e in db.list_entries()} == {"delta"}

    # Select remaining and clear library
    lib.batch_button.click()
    QTest.qWait(260)
    lib.batch_select_all.click()
    QTest.qWait(80)
    assert lib._batch_ids == {ids_by_text["delta"]}
    QTimer.singleShot(350, _accept_confirm)
    lib.batch_delete.click()
    gc.collect()
    QTest.qWait(500)
    gc.collect()
    assert len(db.list_entries()) == 0
    assert lib.detail_stack.currentIndex() == 0

    # i) Settings page segmented anchor scroll, animated stacks, ToggleSwitch, and save pill
    w.show_page("settings")
    QTest.qWait(350)
    settings_page = w.settings
    settings_page._section_buttons[2].click()
    QTest.qWait(400)
    assert settings_page._scroll.verticalScrollBar().value() > 0

    deepl_idx = settings_page.provider_combo.findData("deepl")
    settings_page.provider_combo.setCurrentIndex(deepl_idx)
    assert settings_page.provider_stack.currentIndex() == 3
    QTest.qWait(350)
    assert not settings_page.provider_stack.findChildren(_TransitionOverlay)

    settings_page.llm_cloud_tab.click()
    assert settings_page.llm_stack.currentIndex() == 1
    QTest.qWait(350)
    assert not settings_page.llm_stack.findChildren(_TransitionOverlay)

    orig_auto_select = settings_page.auto_select_switch.isChecked()
    settings_page.auto_select_switch.click()
    QTest.qWait(220)
    expected = 0.0 if orig_auto_select else 1.0
    assert settings_page.auto_select_switch._pos == expected
    settings_page.auto_select_switch.click()
    QTest.qWait(220)
    assert settings_page.auto_select_switch._pos == (1.0 if orig_auto_select else 0.0)

    mymemory_idx = settings_page.provider_combo.findData("mymemory")
    settings_page.provider_combo.setCurrentIndex(mymemory_idx)
    QTest.qWait(350)

    settings_page.save_button.click()
    QTest.qWait(150)
    assert settings_page.save_status.isVisible()
    assert "已保存" in settings_page.save_status.text()

    w.quit()
    db.close()
    print("MOTION_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
