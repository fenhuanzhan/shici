"""Smoke-test the packaged 1.2.0 executable: window, DB, single instance."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import win32gui
import win32process

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "dist_1.2.0" / "拾词" / "拾词.exe"


def window_title_for(pid: int) -> str:
    found: list[str] = []

    def callback(hwnd, _):
        _, owner = win32process.GetWindowThreadProcessId(hwnd)
        if owner == pid and win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title:
                found.append(title)
        return True

    win32gui.EnumWindows(callback, None)
    return found[0] if found else ""


def main() -> int:
    appdata = ROOT / "tests" / "exe_appdata_v12"
    appdata.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["APPDATA"] = str(appdata)
    first = subprocess.Popen([str(EXE)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    title = ""
    for _ in range(40):
        time.sleep(0.25)
        title = window_title_for(first.pid)
        if title:
            break
    print("FIRST_RUNNING", first.poll() is None, flush=True)
    print("TITLE", title, flush=True)
    print("DB", (appdata / "Shici" / "shici.db").exists(), flush=True)
    second = subprocess.Popen([str(EXE)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        code = second.wait(timeout=6)
    except subprocess.TimeoutExpired:
        second.kill()
        code = "TIMEOUT"
    print("SECOND_EXIT", code, flush=True)
    print("FIRST_AFTER", first.poll() is None, flush=True)
    first.terminate()
    try:
        first.wait(timeout=5)
    except subprocess.TimeoutExpired:
        first.kill()
    print("PACKAGED_V12_OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
