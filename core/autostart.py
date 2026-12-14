"""Windows startup registration (HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run)."""

from __future__ import annotations

import sys
import winreg
from pathlib import Path

from core.paths import APP_NAME_EN

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup_command() -> str:
    """Build the command registered for Windows sign-in startup."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --startup'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else exe
    entry = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{launcher}" "{entry}" --startup'


def is_autostart_enabled(value_name: str = APP_NAME_EN) -> bool:
    """Return True if the Run registry entry currently exists."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, value_name)
            return bool(str(value or "").strip())
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_autostart(enabled: bool, *, value_name: str = APP_NAME_EN) -> tuple[bool, str]:
    """Enable or disable sign-in startup in HKCU Run."""
    try:
        if enabled:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH) as key:
                winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
                ) as key:
                    winreg.DeleteValue(key, value_name)
            except FileNotFoundError:
                pass
        return True, ""
    except OSError as exc:
        return False, str(exc)


def sync_autostart(enabled: bool, *, value_name: str = APP_NAME_EN) -> None:
    """Refresh the registered executable path when autostart is enabled."""
    if not enabled:
        return
    try:
        cmd = startup_command()
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_READ | winreg.KEY_SET_VALUE,
        ) as key:
            try:
                current, _ = winreg.QueryValueEx(key, value_name)
            except FileNotFoundError:
                current = ""
            if current != cmd:
                winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, cmd)
    except OSError:
        pass
