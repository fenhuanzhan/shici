"""Full-screen region selector used by the OCR shortcut."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeyEvent, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui.theme import ACCENT, INK


class ScreenCaptureOverlay(QWidget):
    """Dim the desktop and let the user drag a rectangle to OCR."""

    selected = Signal(QImage)
    cancelled = Signal()

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._origin: QPoint | None = None
        self._current: QPoint | None = None
        self._shot = QImage()
        self._done = False
        self._source_rect = QRect()

    # ------------------------------------------------------------------ setup
    def start(self) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            self.cancelled.emit()
            self.close()
            return
        virtual = QRect()
        for screen in screens:
            virtual = virtual.united(screen.geometry())
        self._source_rect = virtual
        self.setGeometry(virtual)
        self._shot = self._grab_desktop(virtual, screens)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.grabKeyboard()

    def _grab_desktop(self, virtual: QRect, screens) -> QImage:
        image = QImage(virtual.size(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor("#203129"))
        painter = QPainter(image)
        for screen in screens:
            pixmap = screen.grabWindow(0)
            if pixmap.isNull():
                continue
            target = QRect(screen.geometry().topLeft() - virtual.topLeft(), screen.geometry().size())
            painter.drawPixmap(target, pixmap)
        painter.end()
        return image

    def _selection_rect(self) -> QRect:
        if self._origin is None or self._current is None:
            return QRect()
        return QRect(self._origin, self._current).normalized()

    def _pixel_rect(self, rect: QRect) -> QRect:
        if rect.isNull() or self._shot.isNull() or self.width() <= 0:
            return QRect()
        sx = self._shot.width() / max(self.width(), 1)
        sy = self._shot.height() / max(self.height(), 1)
        return QRect(
            int(rect.x() * sx),
            int(rect.y() * sy),
            max(1, int(rect.width() * sx)),
            max(1, int(rect.height() * sy)),
        )

    # ------------------------------------------------------------------ events
    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        if not self._shot.isNull():
            painter.drawImage(self.rect(), self._shot)
        painter.fillRect(self.rect(), QColor(20, 49, 41, 110))
        rect = self._selection_rect()
        if rect.width() > 1 and rect.height() > 1:
            source = self._pixel_rect(rect)
            if not source.isNull():
                painter.drawImage(rect, self._shot, source)
            painter.setPen(QPen(QColor(ACCENT), 2))
            painter.drawRect(rect.adjusted(1, 1, -1, -1))
            label = f"{rect.width()} × {rect.height()}"
            painter.setPen(QColor("#FBF8F1"))
            painter.drawText(rect.x() + 8, max(20, rect.y() - 8), label)
        else:
            painter.setPen(QColor("#FBF8F1"))
            painter.drawText(
                self.rect().adjusted(0, 60, 0, 0),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                "拖动框选要识别的图片区域 · Esc 取消",
            )

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._current = self._origin
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._origin is not None:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        rect = self._selection_rect()
        if rect.width() < 12 or rect.height() < 12:
            self._origin = None
            self._current = None
            self.update()
            return
        source = self._pixel_rect(rect)
        if source.isNull() or self._shot.isNull():
            self._cancel()
            return
        crop = self._shot.copy(source)
        self._done = True
        self.releaseKeyboard()
        self.selected.emit(crop)
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.releaseKeyboard()
        if not self._done:
            self._done = True
            self.cancelled.emit()
        super().closeEvent(event)

    def _cancel(self) -> None:
        self._done = True
        self.releaseKeyboard()
        self.cancelled.emit()
        self.close()
