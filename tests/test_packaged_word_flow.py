"""End-to-end packaged-app check: Word selection -> posted WM_HOTKEY -> popup -> auto-save."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "tests" / "exe_appdata"
EXE = ROOT / "dist" / "拾词" / "拾词.exe"
APP_DIR.mkdir(parents=True, exist_ok=True)
os.environ["APPDATA"] = str(APP_DIR)


def main() -> int:
    import win32api
    import win32com.client
    import win32gui
    from PySide6.QtWidgets import QApplication

    proc = subprocess.Popen(
        [str(EXE)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=0x00000008 | 0x00000200,
    )
    print("APP_PID", proc.pid, flush=True)
    time.sleep(5)

    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = True
    doc = word.Documents.Add()
    doc.Content.Text = "The serendipity of discovery often comes from keeping a curious mind."
    word.Selection.SetRange(4, 15)
    print("WORD_SELECTION", repr(word.Selection.Text), flush=True)
    word.Activate()
    time.sleep(1.2)

    hotkey_hwnd = 0
    import win32process

    def _find_hotkey(hwnd, _):
        nonlocal hotkey_hwnd
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid == proc.pid and "ShiciHotkeyHost" in win32gui.GetWindowText(hwnd):
            hotkey_hwnd = hwnd

    win32gui.EnumWindows(_find_hotkey, None)
    print("HOTKEY_HWND", hotkey_hwnd, flush=True)
    if hotkey_hwnd:
        win32api.PostMessage(hotkey_hwnd, 0x0312, 0x5A11, 0)
        print("WM_HOTKEY_POSTED", flush=True)
    time.sleep(5)

    db_path = APP_DIR / "Shici" / "shici.db"
    rows = []
    if db_path.exists():
        con = sqlite3.connect(str(db_path))
        rows = con.execute("select text, translation, phonetic from entries order by id desc limit 3").fetchall()
        con.close()
    print("ENTRIES", rows, flush=True)

    app = QApplication([])
    shot = ROOT / "tests" / "artifacts" / "exe_word_translation.png"
    app.primaryScreen().grabWindow(0).save(str(shot))
    print("SHOT", shot, flush=True)

    doc.Close(False)
    word.Quit()
    proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
