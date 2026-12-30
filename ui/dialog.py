"""In-app dialogs that share the editorial paper-and-ink visual language."""

from __future__ import annotations

from PySide6.QtCore import QAbstractAnimation, QParallelAnimationGroup, QPoint, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ui import theme
from ui.animation import Motion, dur, stop_anim
from ui.icons import icon
from ui.widgets import icon_button, make_button


class _DialogBase(QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        *,
        icon_name: str = "check",
        danger: bool = False,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self._drag_origin: QPoint | None = None
        self._shown_once = False
        self._closing = False
        self._pending_result: int = QDialog.DialogCode.Rejected
        self._enter_anim: QAbstractAnimation | None = None
        self._exit_anim: QAbstractAnimation | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 16)
        self.card = QFrame()
        self.card.setObjectName("DialogCard")
        self.card.setFixedWidth(430)
        outer.addWidget(self.card)

        body = QVBoxLayout(self.card)
        body.setContentsMargins(20, 18, 20, 18)
        body.setSpacing(theme.SPACE_M)

        heading = QHBoxLayout()
        heading.setSpacing(theme.SPACE_M)
        icon_frame = QFrame()
        icon_frame.setObjectName("DialogIconDanger" if danger else "DialogIcon")
        icon_frame.setFixedSize(40, 40)
        icon_layout = QVBoxLayout(icon_frame)
        icon_layout.setContentsMargins(9, 9, 9, 9)
        mark = QLabel()
        mark.setPixmap(icon(icon_name, theme.DANGER if danger else theme.MOSS, 20).pixmap(20, 20))
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_layout.addWidget(mark)
        heading.addWidget(icon_frame, 0, Qt.AlignmentFlag.AlignTop)

        title_label = QLabel(title)
        title_label.setObjectName("DialogTitle")
        title_label.setWordWrap(True)
        heading.addWidget(title_label, 1, Qt.AlignmentFlag.AlignVCenter)

        close_button = icon_button("close", "关闭", color=theme.MUTED, size=15)
        close_button.clicked.connect(self.reject)
        heading.addWidget(close_button, 0, Qt.AlignmentFlag.AlignTop)
        body.addLayout(heading)

        text_label = QLabel(message)
        text_label.setObjectName("DialogText")
        text_label.setWordWrap(True)
        text_label.setMinimumWidth(360)
        body.addWidget(text_label)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.card.isVisible():
            return
        base = QRectF(self.card.geometry())
        if base.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        layers = 4
        radius = float(theme.RADIUS_L)
        for i in range(layers, 0, -1):
            alpha = max(2, int(16 * ((layers - i + 1) / layers) ** 1.6))
            spread = i * 1.2
            offset_y = i * 0.65
            painter.setBrush(QColor(24, 38, 30, alpha))
            painter.drawRoundedRect(
                base.adjusted(-spread, -spread + offset_y, spread, spread + offset_y),
                radius + spread * 0.35,
                radius + spread * 0.35,
            )
        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_origin)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._shown_once:
            return
        self._shown_once = True
        d = dur(Motion.BASE)
        if d == 0:
            return
        stop_anim(self, "_enter_anim")
        final_pos = self.pos()
        self.setWindowOpacity(0.0)
        self.move(final_pos + QPoint(0, 10))

        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setDuration(d)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(Motion.OUT)

        move = QPropertyAnimation(self, b"pos", self)
        move.setDuration(d)
        move.setStartValue(final_pos + QPoint(0, 10))
        move.setEndValue(final_pos)
        move.setEasingCurve(Motion.OUT)

        group = QParallelAnimationGroup(self)
        group.addAnimation(fade)
        group.addAnimation(move)
        group.finished.connect(self._on_enter_finished)
        self._enter_anim = group
        group.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)

    def _on_enter_finished(self) -> None:
        self.setWindowOpacity(1.0)
        anim = self._enter_anim
        self._enter_anim = None
        if anim is not None:
            try:
                anim.deleteLater()
            except RuntimeError:
                pass

    def done(self, r: int) -> None:  # noqa: N802
        if self._closing:
            return
        d = dur(theme.MOTION_FAST)
        if d == 0 or not self.isVisible():
            super().done(r)
            return
        self._closing = True
        self._pending_result = r
        stop_anim(self, "_enter_anim")
        stop_anim(self, "_exit_anim")
        self.setResult(r)

        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setDuration(d)
        fade.setStartValue(float(self.windowOpacity()))
        fade.setEndValue(0.0)
        fade.setEasingCurve(Motion.EXIT)
        fade.finished.connect(self._on_exit_finished)
        self._exit_anim = fade
        fade.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)

    def _on_exit_finished(self) -> None:
        anim = self._exit_anim
        self._exit_anim = None
        if anim is not None:
            try:
                anim.deleteLater()
            except RuntimeError:
                pass
        QDialog.done(self, self._pending_result)


class ConfirmDialog(_DialogBase):
    """A compact, styled replacement for QMessageBox.question()."""

    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        *,
        confirm_text: str = "确定",
        cancel_text: str = "取消",
        danger: bool = False,
    ):
        super().__init__(
            parent,
            title,
            message,
            icon_name="trash" if danger else "check",
            danger=danger,
        )
        actions = QHBoxLayout()
        actions.setSpacing(9)
        actions.addStretch(1)
        cancel = make_button(cancel_text, "ghost")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        confirm = make_button(confirm_text, "dangerSolid" if danger else "primary")
        confirm.setDefault(True)
        confirm.clicked.connect(self.accept)
        actions.addWidget(confirm)
        self.card.layout().addLayout(actions)

    @classmethod
    def ask(
        cls,
        parent: QWidget | None,
        title: str,
        message: str,
        *,
        confirm_text: str = "确定",
        cancel_text: str = "取消",
        danger: bool = False,
    ) -> bool:
        dialog = cls(
            parent,
            title,
            message,
            confirm_text=confirm_text,
            cancel_text=cancel_text,
            danger=danger,
        )
        result = dialog.exec()
        dialog.deleteLater()
        return result == QDialog.DialogCode.Accepted


class InfoDialog(_DialogBase):
    """A quiet, single-button completion message."""

    def __init__(self, parent: QWidget | None, title: str, message: str):
        super().__init__(parent, title, message, icon_name="check")
        actions = QHBoxLayout()
        actions.addStretch(1)
        confirm = make_button("好", "primary")
        confirm.setDefault(True)
        confirm.clicked.connect(self.accept)
        actions.addWidget(confirm)
        self.card.layout().addLayout(actions)

    @classmethod
    def show_message(cls, parent: QWidget | None, title: str, message: str) -> None:
        dialog = cls(parent, title, message)
        dialog.exec()
        dialog.deleteLater()
