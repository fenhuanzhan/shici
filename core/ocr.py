"""Lightweight local OCR using RapidOCR (PP-OCR models on ONNX Runtime)."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage

from core.textutil import clean_selection


@dataclass(slots=True)
class OCRResult:
    text: str
    confidence: float
    line_count: int


_engine = None
_engine_lock = threading.Lock()


def _get_engine():
    """Lazily create the model; initialization costs a few seconds once."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                from rapidocr_onnxruntime import RapidOCR

                _engine = RapidOCR()
    return _engine


def _qimage_to_bgr(image: QImage) -> np.ndarray:
    if image.isNull():
        raise ValueError("empty image")
    rgb = image.convertToFormat(QImage.Format.Format_RGB888)
    width, height = rgb.width(), rgb.height()
    stride = rgb.bytesPerLine()
    raw = np.frombuffer(rgb.bits(), dtype=np.uint8, count=stride * height)
    rows = raw.reshape(height, stride)[:, : width * 3].reshape(height, width, 3)
    return rows[:, :, ::-1].copy()


def _normalize_text(text: str) -> str:
    text = (text or "").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    # OCR often inserts spaces between Chinese glyphs; remove those but keep
    # spaces between Latin words.
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff，。！？；：、“”‘’（）《》])", "", text)
    text = re.sub(r"(?<=[，。！？；：、“”‘’（）《》])\s+(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return clean_selection(text.strip(), max_chars=6000)


def recognize(image: QImage) -> OCRResult:
    """Synchronously recognize text in a QImage."""
    array = _qimage_to_bgr(image)
    result, _elapse = _get_engine()(array)
    if not result:
        return OCRResult("", 0.0, 0)

    items: list[tuple[float, float, str, float]] = []
    for row in result:
        try:
            box, text, score = row[0], str(row[1]), float(row[2])
        except (IndexError, TypeError, ValueError):
            continue
        if not text.strip():
            continue
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        items.append((sum(ys) / max(len(ys), 1), sum(xs) / max(len(xs), 1), text, score))
    items.sort(key=lambda item: (round(item[0] / 8), item[1]))
    text = _normalize_text("\n".join(item[2] for item in items))
    confidence = sum(item[3] for item in items) / len(items) if items else 0.0
    return OCRResult(text, confidence, len(items))


class OCRWorker(QThread):
    finished_text = Signal(str, float)
    failed = Signal(str, str)

    def __init__(self, image: QImage, parent=None):
        super().__init__(parent)
        self._image = image.copy()

    def run(self) -> None:
        try:
            result = recognize(self._image)
            if not result.text:
                self.failed.emit("图片中没有识别到文字", "请换一张更清晰、文字更完整的图片")
                return
            self.finished_text.emit(result.text, result.confidence)
        except Exception as exc:  # keep the UI alive even if the model is missing
            self.failed.emit(
                "OCR 识别失败，请确认已安装 OCR 组件",
                f"{type(exc).__name__}: {exc}",
            )
