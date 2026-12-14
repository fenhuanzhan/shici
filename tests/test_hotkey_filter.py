"""Smoke test for the application-level WM_HOTKEY filter."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.hotkey import WM_HOTKEY, GlobalHotkey


def main() -> None:
    app = QApplication([])
    hotkey = GlobalHotkey("Alt+Q")
    print("REGISTERED", hotkey.registered, flush=True)
    state = {"activated": False}

    def activated() -> None:
        state["activated"] = True
        print("ACTIVATED", flush=True)
        app.quit()

    hotkey.activated.connect(activated)
    QTimer.singleShot(
        300,
        lambda: ctypes.windll.user32.PostMessageW(
            int(hotkey._host.winId()), WM_HOTKEY, hotkey._hotkey_id, 0
        ),
    )
    QTimer.singleShot(1800, app.quit)
    app.exec()
    print("HOTKEY_FILTER_OK" if state["activated"] else "HOTKEY_FILTER_FAIL", flush=True)
    hotkey.close()


if __name__ == "__main__":
    main()
