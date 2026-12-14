"""Render the source SVG into PNG and multi-size Windows ICO assets."""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
SVG = ASSETS / "logo.svg"


def main() -> int:
    app = QGuiApplication([])
    renderer = QSvgRenderer(str(SVG))
    if not renderer.isValid():
        raise SystemExit(f"invalid SVG: {SVG}")

    rendered = {}
    for size in (16, 24, 32, 48, 64, 128, 256, 512, 1024):
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        path = ASSETS / f"logo_{size}.png"
        image.save(str(path))
        rendered[size] = path

    (ASSETS / "logo.png").write_bytes(rendered[512].read_bytes())
    large = Image.open(rendered[256]).convert("RGBA")
    large.save(ASSETS / "logo.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("ICONS", (ASSETS / "logo.png").stat().st_size, (ASSETS / "logo.ico").stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
