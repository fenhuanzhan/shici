from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core.database import Database
from core.selection import CapturedSelection
from core.translator import TranslationResult
from ui import theme
from ui.floating import FloatingOrb, ReviewPopup, TranslationPopup

OUT = Path(__file__).resolve().parent / "artifacts"
OUT.mkdir(exist_ok=True)


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())

    captured = CapturedSelection(
        text="serendipity",
        context="It was pure serendipity that the two researchers met at the conference.",
        source_app="Microsoft Edge",
        source_title="A Dataset and Benchmark for.pdf",
        hwnd=0,
        method="clipboard",
    )
    result = TranslationResult(
        source="serendipity",
        translation="意外发现美好事物的能力；机缘巧合",
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˌserənˈdɪpəti",
        note="n. 意外发现珍奇事物的本领",
    )
    popup = TranslationPopup()
    popup.present_result(captured, result)
    QTest.qWait(350)
    popup.grab().save(str(OUT / "06_translation_popup.png"))
    popup.dismiss()

    db = Database(str(OUT / "demo.db"))
    rows = db.list_entries(limit=1)
    review = ReviewPopup()
    review.set_entry(rows[0], 0, 5)
    review.show_at_side()
    QTest.qWait(300)
    review.grab().save(str(OUT / "07_review_popup.png"))
    review.reveal()
    QTest.qWait(250)
    review.grab().save(str(OUT / "08_review_popup_revealed.png"))
    review.dismiss()

    orb = FloatingOrb()
    orb.set_due_count(6)
    orb.move_to(1100, 500)
    orb.show()
    QTest.qWait(300)
    orb.grab().save(str(OUT / "09_orb.png"))
    orb.close()
    print("FLOATING_SHOTS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
