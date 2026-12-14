"""Offscreen smoke test for screen-region OCR → translation → notebook flow."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["APPDATA"] = str(ROOT / "tests" / "appdata_ocr")

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from app.controller import AppController


def main() -> None:
    app = QApplication([])
    controller = AppController(app)
    controller.popup._pinned = True  # offscreen has no active window; keep card visible
    image = QImage(str(ROOT / "tests" / "artifacts" / "ocr_sample.png"))
    print("IMAGE", image.width(), image.height(), flush=True)
    controller._on_ocr_region(image)

    deadline = time.monotonic() + 45
    while time.monotonic() < deadline and controller._current_result is None:
        app.processEvents()
        time.sleep(0.05)

    result = controller._current_result
    if result is None:
        print("OCR_FLOW_FAIL: no translation result", flush=True)
    else:
        print("OCR_FLOW_OK", flush=True)
        print("PROVIDER", result.provider, flush=True)
        print("SOURCE", result.source[:80], flush=True)
        print("TRANSLATION", result.translation[:100], flush=True)
        print("POPUP_VISIBLE", controller.popup.isVisible(), flush=True)
    controller.shutdown()
    app.quit()


if __name__ == "__main__":
    main()
