"""Render the in-app delete dialog for visual review."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ui import theme  # noqa: E402
from ui.dialog import ConfirmDialog  # noqa: E402


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.stylesheet())
    dialog = ConfirmDialog(
        None,
        "删除词条",
        "确定要从生词本中删除「serendipity」吗？\n这次操作无法撤销。",
        confirm_text="删除",
        cancel_text="保留",
        danger=True,
    )
    dialog.show()
    dialog.raise_()

    def save_and_close() -> None:
        output = Path(__file__).resolve().parent / "artifacts" / "10_delete_dialog.png"
        output.parent.mkdir(exist_ok=True)
        dialog.grab().save(str(output))
        print(f"DIALOG_SHOT {output}")
        dialog.accept()

    QTimer.singleShot(350, save_and_close)
    dialog.exec()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
