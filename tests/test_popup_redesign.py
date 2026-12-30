"""Tests for P0 TranslationPopup redesign, formatting helpers, and DPI/edge safety."""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_p0_")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFontMetrics, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from core.database import Database
from core.selection import CapturedSelection
from core.translator import TranslationResult
from ui import theme
from ui.animation import set_reduced_motion
from ui.floating import TranslationPopup
from ui.popup_format import (
    ERROR_TITLES,
    classify_error,
    has_pos,
    parse_word_senses,
    render_senses_html,
)


def _pump(app: QApplication, ms: int) -> None:
    deadline = time.monotonic() + ms / 1000.0
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)


def test_parse_word_senses() -> None:
    youdao = parse_word_senses("n. A；n. B")
    assert youdao == [("n.", "A；B")], f"unexpected youdao parse: {youdao}"
    assert has_pos(youdao) is True
    html_out = render_senses_html(youdao, theme.MUTED, theme.INK)
    assert html_out is not None and "<table" in html_out and "n." in html_out

    ecdict = parse_word_senses("n. 记录；唱片\nv. 记录；录音\nadj. 创纪录的")
    assert len(ecdict) == 3, f"expected 3 POS rows, got {ecdict}"
    assert [p for p, _ in ecdict] == ["n.", "v.", "adj."]

    freedict = parse_word_senses("范式；例子")
    assert has_pos(freedict) is False
    assert render_senses_html(freedict, theme.MUTED, theme.INK) is None
    print("P0_PARSE_SENSES_OK")


def test_classify_error() -> None:
    assert (
        classify_error("无法连接本地模型服务（http://127.0.0.1:8081/v1），请先启动本地模型")
        == "local_service"
    )
    assert classify_error("未填写 API Key", "") == "config"
    assert classify_error("HTTP 401 Unauthorized", "") == "config"
    assert classify_error("网络连接失败，请检查服务地址或网络后重试", "ConnectionError") == "offline"
    assert classify_error("Request timed out", "ReadTimeout") == "offline"
    assert classify_error("服务器返回异常响应", "500 Internal Server Error") == "service"
    assert set(ERROR_TITLES.keys()) == {"offline", "local_service", "config", "service"}
    print("P0_CLASSIFY_ERROR_OK")


def test_short_word_layout(app: QApplication) -> None:
    popup = TranslationPopup()
    cap = CapturedSelection(
        text="serendipity",
        context="Pure serendipity brought them together.",
        source_app="Microsoft Edge",
        source_title="paper.pdf",
        method="clipboard",
    )
    res = TranslationResult(
        source="serendipity",
        translation="n. 意外发现珍奇事物的本领；n. 机缘凑巧",
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˌserənˈdɪpəti",
        note="GRE · 考研",
    )
    popup.present_result(cap, res)
    _pump(app, 60)

    assert popup.phonetic_label.isVisible() is True
    assert popup.translation_label.textFormat() == Qt.TextFormat.RichText
    assert "n." in popup.translation_label.text()
    assert popup.kind_pill.isHidden() is True
    screen = QGuiApplication.screenAt(popup.pos()) or QGuiApplication.primaryScreen()
    if screen and screen.availableGeometry().width() >= theme.POPUP_WIDTH_WORD + 32:
        assert popup.width() == theme.POPUP_WIDTH_WORD, f"got width {popup.width()}"
    popup.dismiss(animated=False)
    app.processEvents()
    print("P0_SHORT_WORD_OK")


def test_multi_pos_multiline_html(app: QApplication) -> None:
    popup = TranslationPopup()
    cap = CapturedSelection(
        text="record",
        context="They plan to record the session for later review.",
        source_app="Microsoft Edge",
        source_title="lecture_notes.pdf",
        method="clipboard",
    )
    res = TranslationResult(
        source="record",
        translation="n. 记录；唱片\nv. 记录；录音\nadj. 创纪录的",
        provider="ECDICT 离线词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˈrekɔːd",
        note="本地词典 · 默认优先",
    )
    popup.present_result(cap, res)
    _pump(app, 60)
    assert popup.translation_label.textFormat() == Qt.TextFormat.RichText
    assert popup.translation_label.text().count("<tr>") == 3, (
        f"expected 3 POS rows in HTML, got: {popup.translation_label.text()}"
    )
    popup.dismiss(animated=False)
    app.processEvents()
    print("P0_MULTI_POS_HTML_OK")


def test_long_paragraph_translation_first(app: QApplication) -> None:
    popup = TranslationPopup()
    long_source = (
        "In this manuscript, we present a comprehensive overview of digital twin "
        "applications within the manufacturing industry, specifically delving into "
        "advancements in sheet metal forming. Despite high production speeds, "
        "cost-effective tooling, and consistent part geometry, continuous forming "
        "batches still suffer from dimensional variability under fluctuating conditions."
    )
    long_translation = (
        "在本手稿中，我们全面综述了数字孪生在制造业中的应用，并重点探讨了钣金成形领域的最新进展。"
        "尽管该工艺具有生产速度快、工装成本低和零件一致性高等优势，但连续成形批次仍面临尺寸变异问题。"
    )
    cap = CapturedSelection(
        text=long_source,
        source_app="Microsoft Edge",
        source_title="review.pdf",
        method="clipboard",
    )
    res = TranslationResult(
        source=long_source,
        translation=long_translation,
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="sentence",
    )
    popup.present_result(cap, res)
    _pump(app, 60)

    assert popup._translation_first is True
    body_idx = popup._card_layout.indexOf(popup.body_widget)
    src_idx = popup._card_layout.indexOf(popup.source_block)
    assert body_idx < src_idx, f"expected body ({body_idx}) before source ({src_idx})"

    popup.source_label.ensurePolished()
    line_h = QFontMetrics(popup.source_label.font()).lineSpacing()
    assert popup.source_scroll.height() <= line_h * 4 + 8, (
        f"source_scroll too tall: {popup.source_scroll.height()} vs 4*{line_h}"
    )

    screen = QGuiApplication.screenAt(popup.pos()) or QGuiApplication.primaryScreen()
    if screen:
        assert popup.height() <= screen.availableGeometry().height()
    popup.dismiss(animated=False)
    app.processEvents()
    print("P0_LONG_PARAGRAPH_OK")


def test_ocr_keeps_anchor_and_visible(app: QApplication) -> None:
    popup = TranslationPopup()
    cap = CapturedSelection(
        text="Figure 3. Latency distribution across pipelines.",
        source_app="",
        method="ocr",
    )
    popup.present_loading(cap)
    _pump(app, 40)
    assert popup.isVisible() is True
    first_x = popup.x()

    res = TranslationResult(
        source=cap.text,
        translation="图 3. 不同流程的延迟分布。",
        provider="MyMemory",
        source_lang="en",
        target_lang="zh-CN",
        kind="sentence",
    )
    popup.present_result(cap, res)
    _pump(app, 60)
    assert popup.isVisible() is True
    assert popup.x() == first_x, f"OCR popup x jumped from {first_x} to {popup.x()}"
    popup.dismiss(animated=False)
    app.processEvents()
    print("P0_OCR_OK")


def test_offline_error_ui(app: QApplication) -> None:
    popup = TranslationPopup()
    cap = CapturedSelection(
        text="serendipity",
        source_app="Microsoft Edge",
        method="clipboard",
    )
    popup.present_error(cap, "网络连接失败，请检查服务地址或网络后重试", "ConnectionError")
    _pump(app, 60)

    assert popup.retry_button.isVisible() is True
    assert popup.save_button.isVisible() is False
    assert popup.status_label.text().strip() != ""
    assert "网络不可用" in popup.translation_label.text()
    popup.dismiss(animated=False)
    app.processEvents()
    print("P0_OFFLINE_ERROR_OK")


def test_latest_wins_controller(app: QApplication) -> None:
    db_path = Path(tempfile.mkdtemp(prefix="shici_lw_")) / "lw.db"
    db = Database(db_path)
    db.set_setting("auto_save", "0")
    with patch("app.controller.Database", return_value=db):
        controller = AppController(app)
    try:
        cap1 = CapturedSelection(text="ephemeral", source_app="Reader", method="clipboard")
        cap2 = CapturedSelection(text="resilient", source_app="Reader", method="clipboard")

        controller._translate_token += 1
        token1 = controller._translate_token
        controller._current_captured = cap1

        controller._translate_token += 1
        token2 = controller._translate_token
        controller._current_captured = cap2
        controller.popup.present_loading(cap2)
        app.processEvents()

        stale = TranslationResult(
            source="ephemeral",
            translation="旧结果：短暂的",
            provider="有道词典",
            source_lang="en",
            target_lang="zh-CN",
            kind="word",
        )
        fresh = TranslationResult(
            source="resilient",
            translation="新结果：有韧性的",
            provider="有道词典",
            source_lang="en",
            target_lang="zh-CN",
            kind="word",
        )
        controller._on_translation_result(token1, stale, allow_auto_save=False)
        _pump(app, 40)
        assert "旧结果" not in controller.popup.translation_label.text()

        controller._on_translation_result(token2, fresh, allow_auto_save=False)
        _pump(app, 40)
        assert "新结果" in controller.popup.translation_label.text()
    finally:
        controller.quit()
        app.processEvents()
        controller.shutdown()
        db.close()
    print("P0_LATEST_WINS_OK")


def test_outside_dismiss_and_shortcuts(app: QApplication) -> None:
    popup = TranslationPopup()
    cap = CapturedSelection(text="clarity", source_app="Reader", method="clipboard")
    res = TranslationResult(
        source="clarity",
        translation="清晰；明晰",
        provider="FreeDict 离线词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
    )

    saves: list[int] = []
    popup.save_requested.connect(lambda: saves.append(1))

    popup.present_result(cap, res)
    _pump(app, 60)
    QTest.keyClick(popup, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    app.processEvents()
    assert len(saves) == 1, f"expected 1 save_requested, got {len(saves)}"

    QTest.keyClick(popup, Qt.Key.Key_Escape)
    _pump(app, 180)
    assert not popup.isVisible(), "Escape did not dismiss popup"

    popup.present_result(cap, res)
    _pump(app, 60)
    outside = QPoint(popup.frameGeometry().right() + 60, popup.frameGeometry().bottom() + 60)
    assert popup._handle_outside_click(outside) is True
    _pump(app, 180)
    assert not popup.isVisible(), "outside click did not dismiss popup"
    print("P0_DISMISS_SHORTCUTS_OK")


def test_screen_edges_and_no_flicker(app: QApplication) -> None:
    popup = TranslationPopup()
    word_cap = CapturedSelection(text="ubiquitous", source_app="Reader", method="clipboard")
    word_res = TranslationResult(
        source="ubiquitous",
        translation="adj. 无处不在的",
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
    )
    long_cap = CapturedSelection(
        text="This is a sufficiently long sentence to verify multi-screen edge clamping across all screen corners.",
        source_app="Reader",
        method="clipboard",
    )
    long_res = TranslationResult(
        source=long_cap.text,
        translation="这是一个足够长的句子，用于验证多屏环境下所有屏幕角落的边界钳制效果。",
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="sentence",
    )

    # No-flicker loading -> result
    popup.present_loading(word_cap)
    app.processEvents()
    start_x = popup.x()
    popup.present_result(word_cap, word_res)
    app.processEvents()
    assert popup.windowOpacity() > 0.9, f"opacity flashed: {popup.windowOpacity()}"
    assert popup.x() == start_x, f"x jumped: {start_x} -> {popup.x()}"
    popup.dismiss(animated=False)
    app.processEvents()

    # Screen edges across all attached screens
    for cap, res in ((word_cap, word_res), (long_cap, long_res)):
        popup.present_result(cap, res)
        app.processEvents()
        for scr in QGuiApplication.screens():
            geo = scr.availableGeometry()
            for anchor in (
                QPoint(geo.left() + 2, geo.top() + 2),
                QPoint(geo.right() - 2, geo.top() + 2),
                QPoint(geo.left() + 2, geo.bottom() - 2),
                QPoint(geo.right() - 2, geo.bottom() - 2),
                geo.center(),
            ):
                rect = popup._target_geometry(anchor)
                assert geo.contains(rect), f"{rect} outside {geo}"
        popup.dismiss(animated=False)
        app.processEvents()
    print("P0_EDGES_NO_FLICKER_OK")


def test_reduced_motion(app: QApplication) -> None:
    set_reduced_motion(True)
    popup = TranslationPopup()
    try:
        cap = CapturedSelection(text="calm", source_app="Reader", method="clipboard")
        popup.present_loading(cap)
        _pump(app, 200)
        assert popup.style_pulse._timer.isActive() is False
        assert popup.windowOpacity() == 1.0
        popup.dismiss(animated=False)
        app.processEvents()
    finally:
        set_reduced_motion(False)
    print("P0_REDUCED_MOTION_OK")


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())

    test_parse_word_senses()
    test_classify_error()
    test_short_word_layout(app)
    test_multi_pos_multiline_html(app)
    test_long_paragraph_translation_first(app)
    test_ocr_keeps_anchor_and_visible(app)
    test_offline_error_ui(app)
    test_latest_wins_controller(app)
    test_outside_dismiss_and_shortcuts(app)
    test_screen_edges_and_no_flicker(app)
    test_reduced_motion(app)
    print("POPUP_REDESIGN_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
