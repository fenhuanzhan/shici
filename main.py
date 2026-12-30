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


def _listen_single_instance(server: QLocalServer) -> int | None:
    """Listen for the single-instance pipe.

    Returns ``None`` when this process owns the server, otherwise an exit code
    for a safe shutdown after handing activation to the already-running app.
    """
    if server.listen(SERVER_NAME):
        return None
    # The other instance may have just started listening after our first probe.
    if _notify_existing_instance():
        return 0
    # Still cannot listen: clean a potentially stale socket from a crash and
    # retry exactly once.
    server.close()
    QLocalServer.removeServer(SERVER_NAME)
    if server.listen(SERVER_NAME):
        return None
    # A live instance may still own the name; wake it and exit without starting
    # a second controller.
    _notify_existing_instance()
    return 0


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
    exit_code = _listen_single_instance(server)
    if exit_code is not None:
        server.close()
        return exit_code

    controller = AppController(app, single_server=server)
    app.aboutToQuit.connect(controller.shutdown)
    start_hidden = "--startup" in sys.argv[1:]
    controller.start(start_hidden=start_hidden)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
