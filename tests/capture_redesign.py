"""Capture before/after screenshots and latency/edge metrics for TranslationPopup."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _run_all_scales(out_dir: Path) -> int:
    scales = ["1.0", "1.25", "1.5"]
    for scale in scales:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--out",
            str(out_dir),
            "--scale",
            scale,
        ]
        print(f"=== capturing scale {scale} ===", flush=True)
        proc = subprocess.run(cmd, env=env, cwd=str(ROOT))
        if proc.returncode != 0:
            print(f"FAILED scale {scale} exit={proc.returncode}", flush=True)
            return proc.returncode
    return 0


def _capture_scale(out_dir: Path, scale: float) -> int:
    os.environ["QT_SCALE_FACTOR"] = str(scale)
    os.environ["APPDATA"] = tempfile.mkdtemp(prefix="shici_cap_")

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from core.selection import CapturedSelection
    from core.translator import PolishResult, TranslationResult
    from ui import theme
    from ui.animation import set_reduced_motion
    from ui.floating import TranslationPopup

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())
    set_reduced_motion(True)

    scale_dir = out_dir / f"{scale:g}"
    scale_dir.mkdir(parents=True, exist_ok=True)

    word_cap = CapturedSelection(
        text="serendipity",
        context="It was pure serendipity that the two researchers met at the conference.",
        source_app="Microsoft Edge",
        source_title="A Dataset and Benchmark for.pdf",
        hwnd=0,
        method="clipboard",
    )
    word_youdao_res = TranslationResult(
        source="serendipity",
        translation="n. 意外发现珍奇事物的本领；n. 机缘凑巧",
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˌserənˈdɪpəti",
        note="GRE · 考研",
    )

    offline_cap = CapturedSelection(
        text="paradigm",
        context="This paper introduces a new paradigm for multimodal document understanding.",
        source_app="SumatraPDF",
        source_title="survey_2026.pdf",
        hwnd=0,
        method="clipboard",
    )
    offline_res = TranslationResult(
        source="paradigm",
        translation="范式；例子",
        provider="FreeDict 离线词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˈpeɪ.ɹə.daɪm",
        note="本地词典 · 默认优先",
    )

    multi_cap = CapturedSelection(
        text="record",
        context="They plan to record the session for later review.",
        source_app="Microsoft Edge",
        source_title="lecture_notes.pdf",
        hwnd=0,
        method="clipboard",
    )
    multi_res = TranslationResult(
        source="record",
        translation="n. 记录；唱片\nv. 记录；录音\nadj. 创纪录的",
        provider="ECDICT 离线词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="word",
        phonetic="ˈrekɔːd",
        note="本地词典 · 默认优先",
    )

    phrase_cap = CapturedSelection(
        text="state of the art",
        context="Our model achieves state of the art accuracy on the standard benchmark.",
        source_app="Microsoft Edge",
        source_title="benchmark.pdf",
        hwnd=0,
        method="clipboard",
    )
    phrase_res = TranslationResult(
        source="state of the art",
        translation="最先进的；最高水平",
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="phrase",
    )

    long_source = (
        "In this manuscript, we present a comprehensive overview of digital twin "
        "applications within the manufacturing industry, specifically delving into "
        "advancements in sheet metal forming. Despite high production speeds, "
        "cost-effective tooling, and consistent part geometry, continuous forming "
        "batches still suffer from dimensional variability under fluctuating "
        "lubrication and thermal boundary conditions across extended operating cycles, "
        "which directly affects assembly tolerances and final yield control."
    )
    long_translation = (
        "在本手稿中，我们全面综述了数字孪生在制造业中的应用，并重点探讨了钣金成形领域的最新进展。"
        "尽管该工艺具有生产速度快、工装成本低和零件几何一致性高等优势，"
        "但在润滑条件与热边界条件持续波动的情况下，连续成形批次仍面临尺寸变异问题，"
        "这会直接影响装配公差与最终良品率控制。"
    )
    long_cap = CapturedSelection(
        text=long_source,
        context="",
        source_app="Microsoft Edge",
        source_title="digital_twin_review.pdf",
        hwnd=0,
        method="clipboard",
    )
    long_res = TranslationResult(
        source=long_source,
        translation=long_translation,
        provider="有道词典",
        source_lang="en",
        target_lang="zh-CN",
        kind="sentence",
    )

    ocr_source = (
        "Figure 3. Comparison of latency distributions\n"
        "across local dictionary lookup and neural\n"
        "machine translation pipelines under load."
    )
    ocr_cap = CapturedSelection(
        text=ocr_source,
        context="",
        source_app="",
        source_title="",
        hwnd=0,
        method="ocr",
    )
    ocr_res = TranslationResult(
        source=ocr_source,
        translation="图 3. 负载条件下本地词典查询与神经机器翻译流程的延迟分布对比。",
        provider="MyMemory",
        source_lang="en",
        target_lang="zh-CN",
        kind="sentence",
    )

    polish_source = (
        "The method works very good and gives better results than other baselines "
        "in most of the experiments we did."
    )
    polish_cap = CapturedSelection(
        text=polish_source,
        context="",
        source_app="Microsoft Word",
        source_title="draft_v2.docx",
        hwnd=0,
        method="clipboard",
    )
    polish_res = PolishResult(
        source=polish_source,
        polished=(
            "The proposed method performs robustly and outperforms existing baselines "
            "across the majority of our experiments."
        ),
        style="fluent",
        style_label="自然流畅",
        provider="local/gemma",
        language="en",
    )

    popup = TranslationPopup()

    def snap(name: str, action) -> tuple[int, int]:
        action()
        popup._outside_timer.stop()
        QTest.qWait(120)
        app.processEvents()
        assert popup.isVisible(), f"popup hidden before capture for {name}"
        if name != "word_loading":
            assert popup.provider_chip.isVisible(), f"provider_chip hidden for {name}"
        w, h = popup.width(), popup.height()
        popup.grab().save(str(scale_dir / f"{name}.png"))
        assert popup.isVisible(), f"popup hidden during capture for {name}"
        popup.dismiss(animated=False)
        app.processEvents()
        return w, h

    sizes: dict[str, list[int]] = {}
    sizes["word_loading"] = list(
        snap("word_loading", lambda: popup.present_loading(word_cap))
    )
    sizes["word_youdao"] = list(
        snap("word_youdao", lambda: popup.present_result(word_cap, word_youdao_res))
    )
    sizes["word_offline"] = list(
        snap("word_offline", lambda: popup.present_result(offline_cap, offline_res))
    )
    sizes["word_multi_pos"] = list(
        snap("word_multi_pos", lambda: popup.present_result(multi_cap, multi_res))
    )
    sizes["phrase"] = list(
        snap("phrase", lambda: popup.present_result(phrase_cap, phrase_res))
    )
    sizes["long_paragraph"] = list(
        snap("long_paragraph", lambda: popup.present_result(long_cap, long_res))
    )
    sizes["ocr"] = list(
        snap("ocr", lambda: popup.present_result(ocr_cap, ocr_res))
    )
    sizes["error_offline"] = list(
        snap(
            "error_offline",
            lambda: popup.present_error(
                word_cap,
                "网络连接失败，请检查服务地址或网络后重试",
                "ConnectionError",
            ),
        )
    )
    sizes["error_local"] = list(
        snap(
            "error_local",
            lambda: popup.present_error(
                word_cap,
                "无法连接本地模型服务（http://127.0.0.1:8081/v1），请先启动本地模型",
                "ConnectionRefusedError",
                engine_mode="local",
            ),
        )
    )

    def _do_saved() -> None:
        popup.present_result(word_cap, word_youdao_res)
        app.processEvents()
        popup.mark_saved({"id": 1, "text": "serendipity"}, True, 1)

    sizes["saved"] = list(snap("saved", _do_saved))
    sizes["polish"] = list(
        snap("polish", lambda: popup.present_polished(polish_cap, polish_res))
    )

    # Latency measurements (15 iterations each)
    def measure(cap: CapturedSelection, res: TranslationResult) -> dict[str, float | list[int]]:
        load_ms: list[float] = []
        res_ms: list[float] = []
        final_size = [0, 0]
        # warm up once
        popup.present_loading(cap)
        app.processEvents()
        popup.present_result(cap, res)
        app.processEvents()
        popup.dismiss(animated=False)
        app.processEvents()

        for _ in range(15):
            t0 = time.perf_counter()
            popup.present_loading(cap)
            app.processEvents()
            load_ms.append((time.perf_counter() - t0) * 1000.0)

            t1 = time.perf_counter()
            popup.present_result(cap, res)
            app.processEvents()
            res_ms.append((time.perf_counter() - t1) * 1000.0)

            final_size = [popup.width(), popup.height()]
            popup.dismiss(animated=False)
            app.processEvents()

        return {
            "loading_median_ms": round(statistics.median(load_ms), 2),
            "result_median_ms": round(statistics.median(res_ms), 2),
            "final_width": final_size[0],
            "final_height": final_size[1],
        }

    latency = {
        "word_youdao": measure(word_cap, word_youdao_res),
        "long_paragraph": measure(long_cap, long_res),
    }

    # Screen-edge containment check
    screens = QGuiApplication.screens()
    edge_failures: list[dict[str, object]] = []
    for label, cap, res in (
        ("word", word_cap, word_youdao_res),
        ("long", long_cap, long_res),
    ):
        popup.present_result(cap, res)
        app.processEvents()
        for idx, scr in enumerate(screens):
            geo = scr.availableGeometry()
            anchors = {
                "top_left": QPoint(geo.left() + 2, geo.top() + 2),
                "top_right": QPoint(geo.right() - 2, geo.top() + 2),
                "bottom_left": QPoint(geo.left() + 2, geo.bottom() - 2),
                "bottom_right": QPoint(geo.right() - 2, geo.bottom() - 2),
                "center": geo.center(),
            }
            for corner, anchor in anchors.items():
                rect = popup._target_geometry(anchor)
                if not geo.contains(rect):
                    edge_failures.append(
                        {
                            "case": label,
                            "screen": idx,
                            "corner": corner,
                            "available": [geo.x(), geo.y(), geo.width(), geo.height()],
                            "popup": [rect.x(), rect.y(), rect.width(), rect.height()],
                        }
                    )
        popup.dismiss(animated=False)
        app.processEvents()

    metrics = {
        "scale": scale,
        "dpr": app.devicePixelRatio(),
        "screen_count": len(screens),
        "sizes": sizes,
        "latency": latency,
        "edge_ok": len(edge_failures) == 0,
        "edge_failures": edge_failures,
    }
    (scale_dir / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    popup.close()
    print(f"CAPTURE_REDESIGN_OK scale={scale} edge_ok={metrics['edge_ok']} screens={len(screens)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--all-scales", action="store_true")
    args = parser.parse_args()
    out_dir = Path(args.out)
    if args.all_scales:
        return _run_all_scales(out_dir)
    return _capture_scale(out_dir, args.scale)


if __name__ == "__main__":
    raise SystemExit(main())
