"""Live drag-to-select smoke test for the packaged app.

Run this while 拾词.exe is running with APPDATA pointed at tests/exe_appdata.
It opens a Tk text window, drags across "serendipity", and then checks the
app database for the automatically collected entry.
"""

from __future__ import annotations

import ctypes
import sqlite3
import time
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont

import win32gui

USER32 = ctypes.windll.user32
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


def app_window_rects() -> list[tuple[int, int, int, int, str]]:
    result: list[tuple[int, int, int, int, str]] = []

    def callback(hwnd: int, _lparam: int) -> bool:
        pid = ctypes.c_ulong()
        USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            import psutil

            name = psutil.Process(pid.value).name()
        except Exception:
            name = ""
        if name == "拾词.exe" and USER32.IsWindowVisible(hwnd):
            rect = win32gui.GetWindowRect(hwnd)
            title = win32gui.GetWindowText(hwnd)
            result.append((rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1], title))
        return True

    win32gui.EnumWindows(callback, 0)
    return result


def drag(start: tuple[int, int], end: tuple[int, int]) -> None:
    USER32.SetCursorPos(start[0], start[1])
    time.sleep(0.15)
    USER32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    for i in range(1, 16):
        x = int(start[0] + (end[0] - start[0]) * i / 15)
        y = int(start[1] + (end[1] - start[1]) * i / 15)
        USER32.SetCursorPos(x, y)
        time.sleep(0.02)
    time.sleep(0.1)
    USER32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def main() -> None:
    root = tk.Tk()
    root.title("Auto select fixture")
    root.geometry("720x240+240+160")
    root.configure(bg="white")
    text_font = tkfont.Font(family="Georgia", size=22)
    widget = tk.Text(root, font=text_font, wrap="word", bd=0, highlightthickness=0)
    widget.pack(fill="both", expand=True, padx=28, pady=28)
    widget.insert("1.0", "serendipity is a happy accident")
    widget.focus_set()

    def run_test() -> None:
        root.update_idletasks()
        root.update()
        root.lift()
        root.attributes("-topmost", True)
        root.attributes("-topmost", False)
        root.focus_force()
        time.sleep(0.3)
        start_box = widget.bbox("1.0")
        end_box = widget.bbox("1.11")
        if not start_box or not end_box:
            print("FIXTURE_BBOX_FAILED")
            root.destroy()
            return
        ox, oy = widget.winfo_rootx(), widget.winfo_rooty()
        start = (ox + start_box[0] + 2, oy + start_box[1] + start_box[3] // 2)
        end = (ox + end_box[0] + end_box[2] - 2, oy + end_box[1] + end_box[3] // 2)
        print("DRAG", start, "->", end)
        drag(start, end)
        time.sleep(3.5)
        print("APP_WINDOWS", app_window_rects())
        root.destroy()

    root.after(600, run_test)
    root.mainloop()
    time.sleep(0.5)
    db_path = Path(__file__).resolve().parent / "exe_appdata" / "Shici" / "shici.db"
    con = sqlite3.connect(db_path)
    rows = con.execute("select text, translation, kind from entries order by id desc limit 3").fetchall()
    con.close()
    print("ENTRIES", rows)


if __name__ == "__main__":
    main()
