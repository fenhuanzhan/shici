"""拾词 — a quiet reading companion for Windows."""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from app.controller import AppController
from core.paths import APP_ID, APP_NAME, APP_NAME_EN, VERSION
from ui import theme
from ui.icons import logo_pixmap

SERVER_NAME = os.environ.get("SHICI_INSTANCE_NAME") or f"{APP_ID}.single"


def _notify_existing_instance() -> bool:
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if not socket.waitForConnected(250):
        return False
    socket.write(b"show")
    socket.flush()
    socket.waitForBytesWritten(250)
    socket.disconnectFromServer()
    return True


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(APP_NAME_EN)
    app.setApplicationVersion(VERSION)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    font = QFont(theme.FONT_SANS, 10)
    font.setHintingPreference(QFont.HintingPreference.PreferDefaultHinting)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    app.setWindowIcon(QIcon(logo_pixmap(64)))
    app.setStyleSheet(theme.stylesheet())

    if _notify_existing_instance():
        return 0

    server = QLocalServer()
    QLocalServer.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)

    controller = AppController(app, single_server=server)
    app.aboutToQuit.connect(controller.shutdown)
    start_hidden = "--startup" in sys.argv[1:]
    controller.start(start_hidden=start_hidden)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
