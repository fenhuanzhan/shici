"""Small hand-drawn line icons, rendered with QPainter (no icon font dependency)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer

from core.paths import resource_path


def _pen(color: str, width: float = 1.7) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _draw(p: QPainter, name: str, color: str) -> None:
    pen = _pen(color)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if name == "home":
        path = QPainterPath()
        path.moveTo(4, 11)
        path.lineTo(12, 4)
        path.lineTo(20, 11)
        p.drawPath(path)
        p.drawLine(QPointF(6.2, 9.5), QPointF(6.2, 20))
        p.drawLine(QPointF(17.8, 9.5), QPointF(17.8, 20))
        p.drawLine(QPointF(6.2, 20), QPointF(17.8, 20))
        p.drawLine(QPointF(10.2, 20), QPointF(10.2, 14.5))
        p.drawLine(QPointF(10.2, 14.5), QPointF(13.8, 14.5))
        p.drawLine(QPointF(13.8, 14.5), QPointF(13.8, 20))
    elif name == "book":
        path = QPainterPath()
        path.moveTo(12, 6.2)
        path.cubicTo(9.4, 4.8, 6.8, 4.5, 3.8, 5.2)
        path.lineTo(3.8, 18.8)
        path.cubicTo(6.8, 18.1, 9.4, 18.4, 12, 19.8)
        path.cubicTo(14.6, 18.4, 17.2, 18.1, 20.2, 18.8)
        path.lineTo(20.2, 5.2)
        path.cubicTo(17.2, 4.5, 14.6, 4.8, 12, 6.2)
        p.drawPath(path)
        p.drawLine(QPointF(12, 6.4), QPointF(12, 19.6))
    elif name == "cards":
        p.drawRoundedRect(QRectF(4.5, 8, 13, 12.5), 2.4, 2.4)
        path = QPainterPath()
        path.moveTo(7.5, 5.5)
        path.lineTo(17.6, 5.5)
        path.quadTo(19.5, 5.5, 19.5, 7.4)
        path.lineTo(19.5, 16.2)
        p.drawPath(path)
        p.drawLine(QPointF(7.8, 12), QPointF(14.2, 12))
        p.drawLine(QPointF(7.8, 15.2), QPointF(12.2, 15.2))
    elif name == "settings":
        p.drawEllipse(QPointF(12, 12), 3.1, 3.1)
        p.drawEllipse(QPointF(12, 12), 7.4, 7.4)
        for x1, y1, x2, y2 in (
            (12, 2.6, 12, 4.4), (12, 19.6, 12, 21.4),
            (2.6, 12, 4.4, 12), (19.6, 12, 21.4, 12),
            (5.5, 5.5, 6.9, 6.9), (17.1, 17.1, 18.5, 18.5),
            (18.5, 5.5, 17.1, 6.9), (6.9, 17.1, 5.5, 18.5),
        ):
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif name == "search":
        p.drawEllipse(QPointF(10.6, 10.6), 6.1, 6.1)
        p.drawLine(QPointF(15.2, 15.2), QPointF(20, 20))
    elif name == "close":
        p.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5))
        p.drawLine(QPointF(17.5, 6.5), QPointF(6.5, 17.5))
    elif name == "minimize":
        p.drawLine(QPointF(6, 12), QPointF(18, 12))
    elif name == "maximize":
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2, 2)
    elif name == "restore":
        p.drawRoundedRect(QRectF(4.5, 8, 10.5, 10.5), 2, 2)
        path = QPainterPath()
        path.moveTo(8.5, 5.5)
        path.lineTo(17.5, 5.5)
        path.quadTo(19.5, 5.5, 19.5, 7.5)
        path.lineTo(19.5, 15.5)
        p.drawPath(path)
    elif name == "speaker":
        path = QPainterPath()
        path.moveTo(4, 9.5)
        path.lineTo(7.2, 9.5)
        path.lineTo(11.2, 5.8)
        path.lineTo(11.2, 18.2)
        path.lineTo(7.2, 14.5)
        path.lineTo(4, 14.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawArc(QRectF(10.5, 8, 6.5, 8), -60 * 16, 120 * 16)
        p.drawArc(QRectF(10.5, 5.5, 10, 13), -55 * 16, 110 * 16)
    elif name == "trash":
        p.drawLine(QPointF(4.5, 6.8), QPointF(19.5, 6.8))
        p.drawLine(QPointF(9.2, 6.8), QPointF(9.8, 4.2))
        p.drawLine(QPointF(9.8, 4.2), QPointF(14.2, 4.2))
        p.drawLine(QPointF(14.2, 4.2), QPointF(14.8, 6.8))
        path = QPainterPath()
        path.moveTo(6.5, 7.2)
        path.lineTo(7.3, 20)
        path.lineTo(16.7, 20)
        path.lineTo(17.5, 7.2)
        p.drawPath(path)
        p.drawLine(QPointF(10.3, 10.5), QPointF(10.6, 16.5))
        p.drawLine(QPointF(13.7, 10.5), QPointF(13.4, 16.5))
    elif name == "copy":
        p.drawRoundedRect(QRectF(8.5, 8.5, 11, 11), 2.2, 2.2)
        path = QPainterPath()
        path.moveTo(5.8, 15.5)
        path.lineTo(5.8, 6.4)
        path.quadTo(5.8, 4.5, 7.7, 4.5)
        path.lineTo(15.5, 4.5)
        p.drawPath(path)
    elif name == "edit":
        p.drawLine(QPointF(4.5, 19.5), QPointF(5.4, 15.6))
        p.drawLine(QPointF(5.4, 15.6), QPointF(15.8, 5.2))
        p.drawLine(QPointF(15.8, 5.2), QPointF(18.8, 8.2))
        p.drawLine(QPointF(18.8, 8.2), QPointF(8.4, 18.6))
        p.drawLine(QPointF(8.4, 18.6), QPointF(4.5, 19.5))
    elif name == "plus":
        p.drawLine(QPointF(12, 5), QPointF(12, 19))
        p.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif name == "play":
        path = QPainterPath()
        path.moveTo(8, 5.5)
        path.lineTo(19, 12)
        path.lineTo(8, 18.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "export":
        p.drawLine(QPointF(12, 4), QPointF(12, 14.5))
        p.drawLine(QPointF(8.2, 7.8), QPointF(12, 4))
        p.drawLine(QPointF(15.8, 7.8), QPointF(12, 4))
        path = QPainterPath()
        path.moveTo(5, 12.5)
        path.lineTo(5, 19.5)
        path.lineTo(19, 19.5)
        path.lineTo(19, 12.5)
        p.drawPath(path)
    elif name == "chevron-down":
        p.drawLine(QPointF(6.5, 9.5), QPointF(12, 15))
        p.drawLine(QPointF(17.5, 9.5), QPointF(12, 15))
    elif name == "chevron-left":
        p.drawLine(QPointF(14.5, 5.5), QPointF(8.5, 12))
        p.drawLine(QPointF(8.5, 12), QPointF(14.5, 18.5))
    elif name == "chevron-right":
        p.drawLine(QPointF(9.5, 5.5), QPointF(15.5, 12))
        p.drawLine(QPointF(15.5, 12), QPointF(9.5, 18.5))
    elif name == "external":
        p.drawRoundedRect(QRectF(4.5, 9.5, 10, 9.5), 2, 2)
        p.drawLine(QPointF(13, 4.5), QPointF(19.5, 4.5))
        p.drawLine(QPointF(19.5, 4.5), QPointF(19.5, 11))
        p.drawLine(QPointF(19.5, 4.5), QPointF(11, 13))
    elif name == "sparkle":
        path = QPainterPath()
        path.moveTo(12, 3.2)
        path.lineTo(13.9, 9.5)
        path.lineTo(20.2, 11.4)
        path.lineTo(13.9, 13.3)
        path.lineTo(12, 19.6)
        path.lineTo(10.1, 13.3)
        path.lineTo(3.8, 11.4)
        path.lineTo(10.1, 9.5)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "wand":
        p.drawLine(QPointF(4.8, 19.2), QPointF(14.8, 9.2))
        p.drawLine(QPointF(12.2, 7.6), QPointF(16.4, 11.8))
        p.drawLine(QPointF(17.5, 4.2), QPointF(17.5, 6.8))
        p.drawLine(QPointF(16.2, 5.5), QPointF(18.8, 5.5))
        p.drawLine(QPointF(8.2, 4.8), QPointF(8.2, 6.8))
        p.drawLine(QPointF(7.2, 5.8), QPointF(9.2, 5.8))
        p.drawLine(QPointF(18.6, 15.2), QPointF(18.6, 17.2))
        p.drawLine(QPointF(17.6, 16.2), QPointF(19.6, 16.2))
    elif name == "check":
        p.drawLine(QPointF(5, 12.5), QPointF(10, 17.5))
        p.drawLine(QPointF(10, 17.5), QPointF(19.5, 6.5))
    elif name == "pin":
        p.drawLine(QPointF(8.2, 15.8), QPointF(4.5, 19.5))
        path = QPainterPath()
        path.moveTo(9.5, 4)
        path.lineTo(20, 14.5)
        path.lineTo(15.3, 14.5)
        path.lineTo(12.8, 18.3)
        path.lineTo(5.7, 11.2)
        path.lineTo(9.5, 8.7)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "clock":
        p.drawEllipse(QPointF(12, 12), 8, 8)
        p.drawLine(QPointF(12, 7.2), QPointF(12, 12.2))
        p.drawLine(QPointF(12, 12.2), QPointF(15.6, 14.2))
    elif name == "layers":
        path = QPainterPath()
        path.moveTo(12, 3.8)
        path.lineTo(20.2, 8.2)
        path.lineTo(12, 12.6)
        path.lineTo(3.8, 8.2)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(4.4, 12.2), QPointF(12, 16.2))
        p.drawLine(QPointF(12, 16.2), QPointF(19.6, 12.2))
        p.drawLine(QPointF(4.4, 15.8), QPointF(12, 19.8))
        p.drawLine(QPointF(12, 19.8), QPointF(19.6, 15.8))
    elif name == "refresh":
        p.drawArc(QRectF(4.5, 4.5, 15, 15), 40 * 16, 250 * 16)
        p.drawLine(QPointF(18.8, 3.8), QPointF(19.4, 8.2))
        p.drawLine(QPointF(19.4, 8.2), QPointF(15.2, 7.5))
    elif name == "eye":
        path = QPainterPath()
        path.moveTo(3.5, 12)
        path.cubicTo(6.5, 6.5, 17.5, 6.5, 20.5, 12)
        path.cubicTo(17.5, 17.5, 6.5, 17.5, 3.5, 12)
        p.drawPath(path)
        p.drawEllipse(QPointF(12, 12), 2.6, 2.6)
    elif name == "arrow-left":
        p.drawLine(QPointF(19, 12), QPointF(5, 12))
        p.drawLine(QPointF(5, 12), QPointF(10.5, 6.5))
        p.drawLine(QPointF(5, 12), QPointF(10.5, 17.5))
    elif name == "scan":
        p.drawLine(QPointF(4, 9), QPointF(4, 4.5))
        p.drawLine(QPointF(4, 4.5), QPointF(8.5, 4.5))
        p.drawLine(QPointF(15.5, 4.5), QPointF(20, 4.5))
        p.drawLine(QPointF(20, 4.5), QPointF(20, 9))
        p.drawLine(QPointF(4, 15), QPointF(4, 19.5))
        p.drawLine(QPointF(4, 19.5), QPointF(8.5, 19.5))
        p.drawLine(QPointF(15.5, 19.5), QPointF(20, 19.5))
        p.drawLine(QPointF(20, 19.5), QPointF(20, 15))
        p.drawLine(QPointF(7, 12), QPointF(17, 12))
    else:
        p.drawEllipse(QPointF(12, 12), 7, 7)


def icon_pixmap(name: str, color: str, size: int = 20, stroke: float = 1.7) -> QPixmap:
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(2.0, 2.0)
    painter.scale(size / 24.0, size / 24.0)
    _draw(painter, name, color)
    painter.end()
    pix.setDevicePixelRatio(2.0)
    return pix


@lru_cache(maxsize=128)
def icon(name: str, color: str, size: int = 20, stroke: float = 1.7) -> QIcon:
    return QIcon(icon_pixmap(name, color, size, stroke))


@lru_cache(maxsize=8)
def logo_pixmap(size: int = 64) -> QPixmap:
    svg = resource_path("assets/logo.svg")
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    try:
        renderer = QSvgRenderer(str(svg))
        if renderer.isValid():
            renderer.render(painter, QRectF(0, 0, size * 2, size * 2))
        else:
            raise ValueError("invalid svg")
    except Exception:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#203129"))
        painter.drawRoundedRect(QRectF(0, 0, size * 2, size * 2), size * 0.4, size * 0.4)
        painter.setPen(QPen(QColor("#F8F2E4"), max(2.0, size / 14)))
        painter.drawText(
            QRectF(0, 0, size * 2, size * 2),
            Qt.AlignmentFlag.AlignCenter,
            "拾",
        )
    painter.end()
    pix.setDevicePixelRatio(2.0)
    return pix


def logo_icon() -> QIcon:
    result = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(logo_pixmap(s))
    return result
