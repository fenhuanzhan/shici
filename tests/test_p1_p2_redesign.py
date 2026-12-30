"""Verification tests for P1 (library, review, floating review/orb) and P2 (shell, dashboard, settings)."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_p1p2_")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from core.database import Database, iso
from ui import library as library_module
from ui import theme
from ui.animation import Motion
from ui.floating import FloatingOrb, ReviewPopup
from ui.mainwindow import MainWindow
from ui.review import _preview_items
from ui.widgets import EntryRow, Pill, StyledComboBox, StyledSpinBox


def _seed_db(db: Database) -> list[int]:
    now = datetime.now(timezone.utc)
    rows = [
        (
            "record",
            "n. 记录；唱片\nv. 记录；录音\nadj. 创纪录的",
            "word",
            "ˈrekɔːd",
            "They plan to record the session for later review.",
            -120,
        ),
        (
            "latent representation",
            "潜在表示",
            "phrase",
            "",
            "The encoder maps raw frames to a latent representation.",
            -90,
        ),
        (
            "The results suggest that the proposed method outperforms the baselines.",
            "结果表明所提出的方法优于基线方法。",
            "sentence",
            "",
            "",
            -60,
        ),
        (
            "serendipity",
            "n. 意外发现珍奇事物的本领；n. 机缘凑巧",
            "word",
            "ˌserənˈdɪpəti",
            "It was pure serendipity that the two researchers met.",
            -30,
        ),
        (
            "ablation study",
            "消融实验",
            "phrase",
            "",
            "We conduct an ablation study on each component.",
            -10,
        ),
        (
            "ubiquitous",
            "adj. 无处不在的",
            "word",
            "juːˈbɪkwɪtəs",
            "Mobile sensors are now ubiquitous in factories.",
            -5,
        ),
    ]
    ids: list[int] = []
    for text, tr, kind, phon, ctx, delta_min in rows:
        entry, _, _ = db.add_or_update_entry(
            text, tr, kind=kind, phonetic=phon, context=ctx, source_app="Edge", source_title="paper.pdf"
        )
        eid = int(entry["id"])
        db.conn.execute(
            "UPDATE entries SET due_at = ? WHERE id = ?",
            (iso(now + timedelta(minutes=delta_min)), eid),
        )
        ids.append(eid)
    db.conn.commit()
    return ids


def test_motion_budget() -> None:
    assert Motion.FAST <= 120
    assert Motion.BASE <= 160
    assert Motion.PAGE <= 200
    assert Motion.SLOW <= 200
    print("P1P2_MOTION_BUDGET_OK")


def test_shell_and_dashboard(w: MainWindow, app: QApplication) -> None:
    assert w.particles._count <= 16, f"too many ambient particles: {w.particles._count}"
    assert w.title_bar.height() <= 42
    assert w.sidebar.review_button.text() == "温故"
    assert w.sidebar.review_button._badge.isVisible() is True
    assert w.sidebar.review_button._badge.text() == "6"

    lines = w.sidebar.shortcut_caps.text().splitlines()
    assert len(lines) == 3, f"expected 3 shortcut lines, got: {lines}"
    assert "翻译" in lines[0] and "润色" in lines[1] and "OCR" in lines[2]

    # Dashboard checks
    all_texts = [lbl.text() for lbl in w.dashboard.findChildren(QLabel)]
    assert all("words & phrases" not in t for t in all_texts)
    assert w.dashboard.translate_button.property("role") == "primary"
    w.dashboard.sparkline.grab()
    print("P1P2_SHELL_DASHBOARD_OK")


def test_library_page(w: MainWindow, db: Database, app: QApplication) -> None:
    w.show_page("library")
    QTest.qWait(220)
    lib = w.library
    assert isinstance(lib.sort_combo, StyledComboBox)
    assert "待温故" in lib.count_label.text()

    rows = list(lib._row_widgets.values())
    assert len(rows) == 6
    pill_texts = [p.text() for r in rows for p in r.findChildren(Pill)]
    assert "单词" in pill_texts and "短语" in pill_texts and "句子" in pill_texts
    assert "词" not in pill_texts and "句" not in pill_texts

    # Multi-POS word renders structured RichText table in detail pane
    record_id = next(eid for eid, r in lib._row_widgets.items() if r.entry["text"] == "record")
    lib._select_entry(record_id)
    app.processEvents()
    assert lib.translation_label.textFormat() == Qt.TextFormat.RichText
    assert lib.translation_label.text().count("<tr>") == 3
    assert "\n" in lib.meta_label.text()

    # Batch mode delete works
    lib.batch_button.click()
    app.processEvents()
    QTest.mouseClick(lib._row_widgets[record_id], Qt.MouseButton.LeftButton)
    app.processEvents()
    orig_ask = library_module.ConfirmDialog.ask
    library_module.ConfirmDialog.ask = staticmethod(lambda *a, **k: True)
    try:
        lib.batch_delete.click()
    finally:
        library_module.ConfirmDialog.ask = orig_ask
    app.processEvents()
    assert len(db.list_entries(limit=20)) == 5
    print("P1P2_LIBRARY_OK")


def test_review_page(w: MainWindow, app: QApplication) -> None:
    # Preview helper avoids mid-word chop on long text
    sample = [
        {"text": "latent representation"},
        {"text": "The results suggest that the proposed method outperforms"},
    ]
    preview = _preview_items(sample, limit=2, max_chars=18)
    assert "…" in preview
    assert "represe" not in preview

    w.show_page("review")
    QTest.qWait(220)
    rev = w.review
    assert rev.rain_review_button.property("role") == "ghost"
    assert rev.ui_review_button.property("role") == "primary"

    rev.start()
    QTest.qWait(220)
    assert rev.stack.currentIndex() == 1
    assert rev.progress.value() == 1, f"expected progress=1 on first card, got {rev.progress.value()}"
    QTest.keyClick(rev, Qt.Key.Key_Space)
    app.processEvents()
    assert rev.answer_box.isVisible()
    QTest.keyClick(rev, Qt.Key.Key_3)
    app.processEvents()
    assert rev.progress.value() == 2
    rev.exit_session()
    app.processEvents()
    print("P1P2_REVIEW_PAGE_OK")


def test_review_popup_and_orb(db: Database, app: QApplication) -> None:
    entry = next(e for e in db.list_entries(limit=20) if e["text"] == "serendipity")
    rp = ReviewPopup()
    rp.set_entry(entry, 0, 5)
    assert rp.progress.value() == 1
    assert rp.translation_label.textFormat() == Qt.TextFormat.RichText
    assert rp.forgot_button.parentWidget() is rp.know_button.parentWidget()
    rp.show_at_side()
    rp.reveal()
    QTest.qWait(180)
    # Check equal width rating buttons (within 2px rounding)
    assert abs(rp.forgot_button.width() - rp.know_button.width()) <= 2, (
        f"unequal rating widths: forgot={rp.forgot_button.width()} know={rp.know_button.width()}"
    )
    rp.dismiss()

    orb = FloatingOrb()
    orb.set_due_count(6)
    orb.show()
    QTest.qWait(80)
    orb.grab()
    orb.close()
    print("P1P2_REVIEW_POPUP_ORB_OK")


def test_settings_page(w: MainWindow, db: Database, app: QApplication) -> None:
    w.show_page("settings")
    QTest.qWait(220)
    sp = w.settings

    titles = [b.text() for b in sp._section_buttons]
    assert titles == ["翻译源", "模型与润色", "快捷键与取词", "温故与界面", "隐私与数据"], titles

    for combo in (
        sp.provider_combo,
        sp.polish_provider_combo,
        sp.polish_style_combo,
        sp.polish_preset_combo,
        sp.cloud_preset_combo,
        sp.openai_format_combo,
    ):
        assert isinstance(combo, StyledComboBox), f"not StyledComboBox: {combo}"

    assert isinstance(sp.interval_spin, StyledSpinBox)
    assert isinstance(sp.batch_spin, StyledSpinBox)

    # Dirty indicator -> Save clears dirty and shows saved
    sp.email_edit.setText("reader@example.com")
    app.processEvents()
    assert sp.save_status.isVisible() is True
    assert sp.save_status.property("dirty") == "true"
    assert "未保存" in sp.save_status.text()

    assert sp.save(show_message=True) is True
    app.processEvents()
    assert sp.save_status.property("dirty") == "false"
    assert "已保存" in sp.save_status.text()
    assert db.get_setting("mymemory_email") == "reader@example.com"
    print("P1P2_SETTINGS_OK")


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())

    test_motion_budget()

    db_path = Path(tempfile.mkdtemp(prefix="shici_p1p2_db_")) / "test.db"
    db = Database(db_path)
    _seed_db(db)
    w = MainWindow(db)
    w.show()
    QTest.qWait(250)
    try:
        test_shell_and_dashboard(w, app)
        test_library_page(w, db, app)
        test_review_page(w, app)
        test_review_popup_and_orb(db, app)
        test_settings_page(w, db, app)
    finally:
        w.quit()
        db.close()

    print("P1_P2_REDESIGN_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
