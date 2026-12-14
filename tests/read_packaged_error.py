"""Read the native error dialog shown by a failed packaged app."""
from __future__ import annotations

import os
import subprocess
import tempfile
import time
from pathlib import Path

import win32con
import win32gui
import win32process

EXE = Path(__file__).resolve().parents[1] / "dist_1.2.0" / "拾词" / "拾词.exe"


def texts(hwnd: int) -> list[str]:
    result: list[str] = []

    def callback(child, _):
        text = win32gui.GetWindowText(child)
        if text:
            result.append(text)
        return True

    win32gui.EnumChildWindows(hwnd, callback, None)
    return result


def main() -> int:
    appdata = Path(tempfile.mkdtemp(prefix="shici_err_"))
    env = os.environ.copy()
    env["APPDATA"] = str(appdata)
    proc = subprocess.Popen([str(EXE)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(4)
    windows: list[tuple[int, str]] = []

    def callback(hwnd, _):
        _, owner = win32process.GetWindowThreadProcessId(hwnd)
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title:
                windows.append((hwnd, title))
        return True

    win32gui.EnumWindows(callback, None)
    for hwnd, title in windows:
        print("WINDOW", hwnd, repr(title), flush=True)
        for child in texts(hwnd):
            print("  CHILD", repr(child), flush=True)
    proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
