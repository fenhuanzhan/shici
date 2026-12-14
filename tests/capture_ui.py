"""Generate screenshots of the main pages with a small seeded vocabulary."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from core.database import Database, iso
from ui import theme
from ui.mainwindow import MainWindow

OUT = Path(__file__).resolve().parent / "artifacts"
OUT.mkdir(exist_ok=True)
DB_PATH = OUT / "demo.db"


def seed(db: Database) -> int:
    db.clear()
    now = datetime.now(timezone.utc)
    samples = [
        (
            "serendipity",
            "意外发现美好事物的能力；机缘巧合",
            "word",
            "ˌserənˈdɪpəti",
            "It was pure serendipity that the two researchers met at the conference.",
            "Microsoft Edge",
            "A Dataset and Benchmark for.pdf",
            now - timedelta(days=4),
        ),
        (
            "latent representation",
            "潜在表示；隐向量",
            "phrase",
            "",
            "The model learns a latent representation that can be transferred to downstream tasks.",
            "Microsoft Edge",
            "A Dataset and Benchmark for.pdf",
            now - timedelta(days=2, hours=3),
        ),
        (
            "The results suggest that the proposed method outperforms the baselines.",
            "结果表明，所提出的方法优于基线方法。",
            "sentence",
            "",
            "The results suggest that the proposed method outperforms the baselines by a large margin.",
            "Adobe Acrobat",
            "benchmark_notes.pdf",
            now - timedelta(days=1, hours=2),
        ),
        (
            "ablation study",
            "消融实验；消融研究",
            "phrase",
            "",
            "We conduct an ablation study to isolate the contribution of each component.",
            "Microsoft Word",
            "paper_draft.docx",
            now - timedelta(hours=8),
        ),
        (
            "robustness",
            "稳健性；鲁棒性",
            "word",
            "rəʊˈbʌstnəs",
            "We evaluate the robustness of the model under distribution shift.",
            "Microsoft Edge",
            "A Dataset and Benchmark for.pdf",
            now - timedelta(hours=4),
        ),
        (
            "fine-grained",
            "细粒度的",
            "word",
            "ˌfaɪn ˈɡreɪnd",
            "Fine-grained classification remains a challenging problem in computer vision.",
            "Microsoft Edge",
            "A Dataset and Benchmark for.pdf",
            now - timedelta(hours=1),
        ),
    ]
    last_id = 0
    for text, translation, kind, phonetic, context, app, title, created in samples:
        entry, _, _ = db.add_or_update_entry(
            text,
            translation,
            kind=kind,
            phonetic=phonetic,
            context=context,
            source_app=app,
            source_title=title,
            now=created,
        )
        last_id = int(entry["id"])
    # A few review logs for the seven-day activity strip.
    ids = [row["id"] for row in db.list_entries(limit=10)]
    for days, rating in ((6, "know"), (5, "fuzzy"), (3, "know"), (2, "know"), (1, "forgot")):
        if ids:
            db.record_review(int(ids[days % len(ids)]), rating, now=now - timedelta(days=days))
    # Make some entries due so today/review pages show meaningful states.
    for entry_id in ids[:3]:
        db.conn.execute("UPDATE entries SET due_at = ? WHERE id = ?", (iso(now - timedelta(hours=2)), entry_id))
    db.conn.commit()
    return last_id


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())
    db = Database(str(DB_PATH))
    seed(db)
    w = MainWindow(db)
    w.show()
    QTest.qWait(500)

    w.show_page("today")
    QTest.qWait(250)
    w.grab().save(str(OUT / "01_today.png"))
    w.show_page("library")
    entries = db.list_entries(limit=1)
    if entries:
        w.library._select_entry(int(entries[0]["id"]))
    QTest.qWait(300)
    w.grab().save(str(OUT / "02_library.png"))
    w.show_page("review")
    QTest.qWait(250)
    w.grab().save(str(OUT / "03_review_idle.png"))
    w.review.start()
    QTest.qWait(200)
    w.review.reveal()
    QTest.qWait(200)
    w.grab().save(str(OUT / "04_review_active.png"))
    w.show_page("settings")
    QTest.qWait(300)
    w.grab().save(str(OUT / "05_settings.png"))
    scroll = w.settings.findChild(QScrollArea)
    if scroll is not None:
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        QTest.qWait(200)
        w.grab().save(str(OUT / "05_settings_bottom.png"))
    w._quitting = True
    w.close()
    app.quit()
    print("SHOTS", sorted(p.name for p in OUT.glob("*.png")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
