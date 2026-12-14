"""Application paths and small cross-module constants."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "拾词"
APP_NAME_EN = "Shici"
APP_ID = "com.shici.reader"
VERSION = "1.4.0"


def app_data_dir() -> Path:
    """Return the per-user data directory, creating it when needed."""
    base = os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    path = root / APP_NAME_EN
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return app_data_dir() / "shici.db"


def log_dir() -> Path:
    path = app_data_dir() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(relative: str) -> Path:
    """Resolve a bundled asset both in development and PyInstaller builds."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS"))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / relative
