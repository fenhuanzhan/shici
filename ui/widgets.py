"""Reusable widgets for the main window and floating panels."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import (
    QAbstractAnimation,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    QTimer,
    QVariantAnimation,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.database import human_time
from core.textutil import classify_text
from ui import theme
from ui.animation import Motion, dur
from ui.icons import icon, icon_pixmap


def apply_text_density(widget: QWidget, text: str, kind: str = "") -> str:
    """Adjust the QSS ``density`` property (``word`` | ``phrase`` | ``sentence``) for legible sizing."""
    normalized = " ".join((text or "").split())
    resolved = kind or classify_text(normalized)
    if "\n" in (text or "").strip() or len(normalized) > 56:
        density = "sentence"
    elif resolved == "sentence" or (len(normalized) > 32 and resolved != "word"):
        density = "sentence" if len(normalized) > 42 else "phrase"
    elif resolved == "phrase" or len(normalized) > 22:
        density = "phrase"
    else:
        density = "word"
    if widget.property("density") != density:
        widget.setProperty("density", density)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
    return density


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None, padding: int = 18, spacing: int = 12):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(spacing)


class Hairline(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Hairline")
        self.setFixedHeight(1)


class Pill(QLabel):
    def __init__(self, text: str, accent: bool = False, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("PillAccent" if accent else "Pill")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)


class ElidedLabel(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full = text or ""
        self.setToolTip(self._full if len(self._full) > 40 else "")
        self._refresh()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refresh()

    def _refresh(self) -> None:
        metrics = self.fontMetrics()
        available = max(10, self.width() - 2)
        self.setText(metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, available))


def make_button(
    text: str,
    role: str = "primary",
    *,
    icon_name: str | None = None,
    icon_color: str | None = None,
    tooltip: str = "",
    parent: QWidget | None = None,
) -> QPushButton:
    button = QPushButton(text, parent)
    button.setProperty("role", role)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        color = icon_color or (theme.CREAM if role in {"primary", "accent"} else theme.INK_SOFT)
        button.setIcon(icon(icon_name, color, 17))
        button.setIconSize(QSize(17, 17))
    if tooltip:
        button.setToolTip(tooltip)
    return button


def icon_button(
    name: str,
    tooltip: str,
    *,
    color: str = theme.INK_SOFT,
    size: int = 18,
    parent: QWidget | None = None,
) -> QPushButton:
    button = QPushButton(parent)
    button.setObjectName("IconButton")
    button.setIcon(icon(name, color, size))
    button.setIconSize(QSize(size, size))
    button.setFixedSize(size + 12, size + 12)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class ToggleSwitch(QAbstractButton):
    """A small, flat on/off switch with smooth knob and color interpolation."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(42, 24)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._pos: float = 0.0
        self._pressed: bool = False
        self._hovered: bool = False
        self._anim: QVariantAnimation | None = None
        self.toggled.connect(self._on_toggled)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(42, 24)

    def _on_toggled(self, checked: bool) -> None:
        target = 1.0 if checked else 0.0
        if self._anim is not None:
            try:
                self._anim.stop()
                self._anim.deleteLater()
            except RuntimeError:
                pass
            self._anim = None
        d = dur(Motion.FAST)
        if not self.isVisible() or d == 0:
            self._pos = target
            self.update()
            return
        anim = QVariantAnimation(self)
        anim.setDuration(d)
        anim.setStartValue(self._pos)
        anim.setEndValue(target)
        anim.setEasingCurve(Motion.OUT)
        anim.valueChanged.connect(self._on_anim_value)
        anim.finished.connect(self._on_anim_finished)
        self._anim = anim
        anim.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)

    def _on_anim_value(self, value: Any) -> None:
        self._pos = float(value)
        self.update()

    def _on_anim_finished(self) -> None:
        self._pos = 1.0 if self.isChecked() else 0.0
        anim = self._anim
        self._anim = None
        if anim is not None:
            try:
                anim.deleteLater()
            except RuntimeError:
                pass
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._pressed:
            self._pressed = False
            self.update()
        super().mouseReleaseEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self.isEnabled():
            painter.setOpacity(0.45)
        if self._anim is None:
            self._pos = 1.0 if self.isChecked() else 0.0
        p = max(0.0, min(1.0, self._pos))

        rect = QRectF(1, 2, self.width() - 2, self.height() - 4)
        off_color = QColor("#CEC3B0" if self._hovered and self.isEnabled() else "#D9D0C0")
        on_color = QColor(theme.ACCENT)
        track_color = QColor(
            round(off_color.red() + (on_color.red() - off_color.red()) * p),
            round(off_color.green() + (on_color.green() - off_color.green()) * p),
            round(off_color.blue() + (on_color.blue() - off_color.blue()) * p),
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track_color)
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)

        knob_size = rect.height() - 4.0
        stretch = 2.5 if self._pressed and self.isEnabled() else 0.0
        knob_w = knob_size + stretch
        min_x = rect.left() + 2.0
        max_x = rect.right() - knob_w - 2.0
        knob_x = min_x + (max_x - min_x) * p
        knob = QRectF(knob_x, rect.top() + 2.0, knob_w, knob_size)
        painter.setBrush(QColor("#FFFDF8"))
        painter.setPen(QPen(QColor(19, 32, 25, 22), 0.8))
        painter.drawRoundedRect(knob, knob_size / 2.0, knob_size / 2.0)

        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.ACCENT), 1.2))
            painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 12, 12)
        painter.end()


class _SegmentPill(QWidget):
    """Sliding indicator pill placed behind segmented bar buttons."""

    def __init__(self, parent: QWidget | None = None, *, style: str = "cream"):
        super().__init__(parent)
        self._style = style
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self._style == "ink":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.INK))
            painter.drawRoundedRect(QRectF(self.rect()), 8.0, 8.0)
        else:
            painter.setPen(QPen(QColor(theme.LINE), 1.0))
            painter.setBrush(QColor(theme.SURFACE))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8.0, 8.0)
        painter.end()


class SegmentedBar(QFrame):
    """Horizontal segmented control with a sliding pill indicator."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        pill_style: str = "cream",
        spacing: int = 2,
    ):
        super().__init__(parent)
        self.setObjectName("SegmentedBar")
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(3, 3, 3, 3)
        self._layout.setSpacing(spacing)
        self._buttons: list[QPushButton] = []
        self._pill = _SegmentPill(self, style=pill_style)
        self._pill.lower()
        self._pill.hide()
        self._anim: QPropertyAnimation | None = None

    def add_button(self, button: QPushButton) -> QPushButton:
        self._buttons.append(button)
        self._layout.addWidget(button)
        button.toggled.connect(self._on_button_toggled)
        return button

    def _on_button_toggled(self, checked: bool) -> None:
        if not checked:
            return
        btn = self.sender()
        if isinstance(btn, QPushButton):
            self.move_indicator(btn, animate=True)

    def move_indicator(self, button: QPushButton, animate: bool = True) -> None:
        target = button.geometry()
        if target.isEmpty():
            return
        if self._anim is not None:
            try:
                self._anim.stop()
                self._anim.deleteLater()
            except RuntimeError:
                pass
            self._anim = None
        d = dur(Motion.BASE) if animate else 0
        if (
            d == 0
            or not self.isVisible()
            or not self._pill.isVisible()
            or self._pill.geometry().isEmpty()
        ):
            self._pill.setGeometry(target)
            self._pill.show()
            self._pill.lower()
            return
        anim = QPropertyAnimation(self._pill, b"geometry", self)
        anim.setDuration(d)
        anim.setStartValue(self._pill.geometry())
        anim.setEndValue(target)
        anim.setEasingCurve(Motion.EMPHASIZED)
        anim.finished.connect(self._on_anim_finished)
        self._anim = anim
        anim.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)

    def _on_anim_finished(self) -> None:
        anim = self._anim
        self._anim = None
        if anim is not None:
            try:
                anim.deleteLater()
            except RuntimeError:
                pass

    def snap_indicator(self) -> None:
        for button in self._buttons:
            if button.isChecked():
                self.move_indicator(button, animate=False)
                break

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self.snap_indicator)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self.snap_indicator)


class CheckMark(QAbstractButton):
    """A compact 18px check box for batch selection."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(18, 18)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(18, 18)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.2, 1.2, self.width() - 2.4, self.height() - 2.4)
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.INK))
            painter.drawRoundedRect(rect, 4.5, 4.5)
            pen = QPen(QColor(theme.CREAM), 1.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawLine(QPointF(4.5, 9.0), QPointF(7.8, 12.2))
            painter.drawLine(QPointF(7.8, 12.2), QPointF(13.6, 5.8))
        else:
            painter.setPen(QPen(QColor(theme.LINE), 1.2))
            painter.setBrush(QColor(theme.SURFACE))
            painter.drawRoundedRect(rect, 4.5, 4.5)
        painter.end()


class StatCard(QFrame):
    def __init__(self, label: str, value: str = "0", hint: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StatCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 14, 17, 14)
        layout.setSpacing(2)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        self.title_label = QLabel(label)
        self.title_label.setObjectName("StatLabel")
        layout.addWidget(self.value_label)
        layout.addWidget(self.title_label)
        if hint:
            hint_label = QLabel(hint)
            hint_label.setObjectName("Faint")
            layout.addWidget(hint_label)

    def set_value(self, value: Any) -> None:
        self.value_label.setText(str(value))


class EntryRow(QFrame):
    clicked = Signal(int)
    checked_changed = Signal(int, bool)

    def __init__(self, entry: dict[str, Any], parent: QWidget | None = None):
        super().__init__(parent)
        self.entry = entry
        self.setObjectName("EntryRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(76)
        self._selected = False
        self._batch_mode = False
        self._pressed = False
        self.setProperty("selected", False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(theme.SPACE_M, theme.SPACE_S + 2, theme.SPACE_M, theme.SPACE_S + 2)
        layout.setSpacing(theme.SPACE_XS)

        top = QHBoxLayout()
        top.setSpacing(theme.SPACE_S)
        self.check = CheckMark(self)
        self.check.setVisible(False)
        self.check.toggled.connect(self._on_check_toggled)
        top.addWidget(self.check)
        source = ElidedLabel(str(entry.get("text", "")))
        source.setObjectName("EntrySource")
        top.addWidget(source, 1)
        phonetic = str(entry.get("phonetic") or "").strip("/ ")
        if phonetic:
            phon = QLabel(f"/{phonetic}/")
            phon.setObjectName("Phonetic")
            top.addWidget(phon)
        kind_label = {"word": "单词", "phrase": "短语", "sentence": "句子"}.get(
            str(entry.get("kind")), "单词"
        )
        top.addWidget(Pill(kind_label, accent=False))
        count = int(entry.get("lookup_count") or 1)
        if count > 1:
            count_label = QLabel(f"×{count}")
            count_label.setObjectName("Faint")
            top.addWidget(count_label)
        layout.addLayout(top)

        translation = ElidedLabel(str(entry.get("translation", "")).replace("\n", " "))
        translation.setObjectName("EntryTranslation")
        layout.addWidget(translation)

        bits = []
        if entry.get("latest_source_app"):
            bits.append(str(entry["latest_source_app"]))
        if entry.get("updated_at"):
            bits.append(human_time(str(entry["updated_at"])))
        if entry.get("occurrence_count") and int(entry["occurrence_count"]) > 1:
            bits.append(f"遇见 {entry['occurrence_count']} 次")
        meta = QLabel("  ·  ".join(bits))
        meta.setObjectName("EntryMeta")
        layout.addWidget(meta)

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        if not self._batch_mode:
            self._apply_selected(self._selected)

    def set_batch_mode(self, enabled: bool) -> None:
        self._batch_mode = bool(enabled)
        self.check.setVisible(self._batch_mode)
        if not self._batch_mode:
            self.check.blockSignals(True)
            self.check.setChecked(False)
            self.check.blockSignals(False)
        self._apply_selected(self.check.isChecked() if self._batch_mode else self._selected)

    def set_checked(self, checked: bool) -> None:
        self.check.blockSignals(True)
        self.check.setChecked(bool(checked))
        self.check.blockSignals(False)
        if self._batch_mode:
            self._apply_selected(bool(checked))

    def is_checked(self) -> bool:
        return self.check.isChecked()

    def _on_check_toggled(self, checked: bool) -> None:
        if not self._batch_mode:
            return
        self._apply_selected(bool(checked))
        self.checked_changed.emit(int(self.entry.get("id") or 0), bool(checked))

    def _apply_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        pressed = self._pressed
        self._pressed = False
        if (
            pressed
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            if self._batch_mode:
                self.check.toggle()
            else:
                self.clicked.emit(int(self.entry.get("id") or 0))
        super().mouseReleaseEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        if not self._selected and not self._batch_mode:
            self._apply_selected(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if not self._selected and not self._batch_mode:
            self._apply_selected(False)
        super().leaveEvent(event)


class EmptyState(QWidget):
    def __init__(
        self,
        icon_name: str,
        title: str,
        body: str,
        action: str | None = None,
        on_action: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 38, 30, 38)
        layout.setSpacing(9)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        image = QLabel()
        image.setPixmap(icon_pixmap(icon_name, theme.MOSS, 48, 1.4))
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(image)
        title_label = QLabel(title)
        title_label.setObjectName("SectionTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)
        body_label = QLabel(body)
        body_label.setObjectName("Muted")
        body_label.setWordWrap(True)
        body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_label.setMaximumWidth(330)
        layout.addWidget(body_label)
        if action:
            button = make_button(action, "ghost")
            if on_action:
                button.clicked.connect(lambda: on_action())
            row = QHBoxLayout()
            row.addStretch(1)
            row.addWidget(button)
            row.addStretch(1)
            layout.addSpacing(3)
            layout.addLayout(row)


class PageHeader(QWidget):
    def __init__(self, kicker: str, title: str, subtitle: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        kicker_label = QLabel(kicker.upper())
        kicker_label.setObjectName("PageKicker")
        layout.addWidget(kicker_label)
        title_label = QLabel(title)
        title_label.setObjectName("PageTitle")
        layout.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setObjectName("PageSubtitle")
            subtitle_label.setWordWrap(True)
            layout.addWidget(subtitle_label)


class StyledComboBox(QComboBox):
    """QComboBox with a crisp vector chevron indicator on the right."""

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(theme.MUTED if self.isEnabled() else theme.LINE)
        pen = QPen(color, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 14.0
        cy = self.height() / 2.0
        painter.drawLine(QPointF(cx - 4.0, cy - 1.8), QPointF(cx, cy + 2.2))
        painter.drawLine(QPointF(cx, cy + 2.2), QPointF(cx + 4.0, cy - 1.8))
        painter.end()


class StyledSpinBox(QSpinBox):
    """QSpinBox with clean vector up/down stepper arrows and a hairline separator."""

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        sep_x = self.width() - 22.0
        painter.setPen(QPen(QColor(theme.LINE), 1.0))
        painter.drawLine(QPointF(sep_x, 6.0), QPointF(sep_x, self.height() - 6.0))
        color = QColor(theme.MUTED if self.isEnabled() else theme.LINE)
        pen = QPen(color, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 11.0
        mid = self.height() / 2.0
        up_y = mid - 4.5
        dn_y = mid + 4.5
        painter.drawLine(QPointF(cx - 3.2, up_y + 1.5), QPointF(cx, up_y - 1.8))
        painter.drawLine(QPointF(cx, up_y - 1.8), QPointF(cx + 3.2, up_y + 1.5))
        painter.drawLine(QPointF(cx - 3.2, dn_y - 1.5), QPointF(cx, dn_y + 1.8))
        painter.drawLine(QPointF(cx, dn_y + 1.8), QPointF(cx + 3.2, dn_y - 1.5))
        painter.end()


class Sparkline(QWidget):
    """Compact 7-day rounded bar chart drawn from (label, value) pairs."""

    def __init__(self, points: list[tuple[str, int]] | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self._points = points or []
        self.setMinimumHeight(108)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_points(self, points: list[tuple[str, int]]) -> None:
        self._points = points
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._points:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width = self.width()
        height = self.height()
        left, right, top, bottom = 14, 14, 24, 24
        chart_w = max(1, width - left - right)
        chart_h = max(1, height - top - bottom)
        n = len(self._points)
        slot_w = chart_w / max(1, n)
        bar_w = max(8.0, min(24.0, slot_w * 0.48))
        max_value = max(1, max(v for _, v in self._points))
        base_y = top + chart_h

        # Top dashed reference line & bottom baseline
        ref_pen = QPen(QColor(theme.LINE), 1.0, Qt.PenStyle.DashLine)
        painter.setPen(ref_pen)
        painter.drawLine(QPointF(left, top), QPointF(width - right, top))
        painter.setPen(QPen(QColor(theme.LINE), 1.0))
        painter.drawLine(QPointF(left, base_y), QPointF(width - right, base_y))

        val_font = QFont(theme.FONT_SANS)
        val_font.setPixelSize(theme.FONT_CAPTION)
        lbl_font = QFont(theme.FONT_SANS)
        lbl_font.setPixelSize(theme.FONT_CAPTION)

        for i, (label, value) in enumerate(self._points):
            cx = left + slot_w * (i + 0.5)
            bx = cx - bar_w / 2.0
            if value > 0:
                bh = max(6.0, (value / max_value) * chart_h)
                by = base_y - bh
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.MOSS))
                painter.drawRoundedRect(QRectF(bx, by, bar_w, bh), 4.0, 4.0)
                painter.setPen(QColor(theme.INK_SOFT))
                painter.setFont(val_font)
                painter.drawText(
                    QRectF(cx - 20.0, by - 18.0, 40.0, 16.0),
                    Qt.AlignmentFlag.AlignCenter,
                    str(value),
                )
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.SURFACE_ALT))
                painter.drawRoundedRect(QRectF(bx, base_y - 2.0, bar_w, 2.0), 1.0, 1.0)

            painter.setPen(QColor(theme.MUTED))
            painter.setFont(lbl_font)
            painter.drawText(
                QRectF(cx - 24.0, base_y + 5.0, 48.0, 17.0),
                Qt.AlignmentFlag.AlignCenter,
                label,
            )
        painter.end()


class _TransitionOverlay(QWidget):
    """Draws snapshot crossfade/slide without attaching QGraphicsEffect to live pages."""

    def __init__(
        self,
        parent: QWidget,
        old_pix: QPixmap,
        new_pix: QPixmap,
        backdrop: str,
        radius: float,
        direction: int,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._old_pix = old_pix
        self._new_pix = new_pix
        self._backdrop = QColor(backdrop)
        self._radius = float(radius)
        self._direction = int(direction)
        self.progress = 0.0

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if self._radius > 0:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), self._radius, self._radius)
            painter.setClipPath(path)
        painter.fillRect(self.rect(), self._backdrop)

        t = max(0.0, min(1.0, float(self.progress)))
        if not self._old_pix.isNull():
            old_alpha = max(0.0, 1.0 - min(1.0, t * 1.6))
            if old_alpha > 0.005:
                old_dy = (-self._direction * 14.0 * t) if self._direction else 0.0
                painter.setOpacity(old_alpha)
                painter.drawPixmap(QPointF(0.0, old_dy), self._old_pix)
        if not self._new_pix.isNull():
            new_dy = (self._direction * 22.0 * (1.0 - t)) if self._direction else (8.0 * (1.0 - t))
            painter.setOpacity(t)
            painter.drawPixmap(QPointF(0.0, new_dy), self._new_pix)
        painter.end()


class FadeStackedWidget(QStackedWidget):
    """QStackedWidget with a snapshot-based directional crossfade."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        backdrop: str = theme.PAPER,
        radius: float = 0.0,
    ):
        super().__init__(parent)
        self._backdrop = backdrop
        self._radius = float(radius)
        self._anim: QVariantAnimation | None = None
        self._overlay: _TransitionOverlay | None = None

    def _end_transition(self) -> None:
        if self._anim is not None:
            try:
                self._anim.stop()
                self._anim.deleteLater()
            except RuntimeError:
                pass
            self._anim = None
        if self._overlay is not None:
            try:
                self._overlay.hide()
                self._overlay.deleteLater()
            except RuntimeError:
                pass
            self._overlay = None

    def fade_to(self, index: int, *, direction: int = 0) -> None:
        if index < 0 or index >= self.count():
            return
        if index == self.currentIndex():
            return
        self._end_transition()

        d = dur(Motion.PAGE)
        if not self.isVisible() or d == 0:
            self.setCurrentIndex(index)
            return

        old_widget = self.currentWidget()
        old_pix = (
            old_widget.grab()
            if old_widget is not None and not old_widget.size().isEmpty()
            else QPixmap()
        )
        self.setCurrentIndex(index)
        page = self.currentWidget()
        if page is not None:
            page.setGeometry(self.rect())
            if page.layout() is not None:
                page.layout().activate()
            new_pix = page.grab() if not page.size().isEmpty() else QPixmap()
        else:
            new_pix = QPixmap()

        overlay = _TransitionOverlay(
            self,
            old_pix,
            new_pix,
            self._backdrop,
            self._radius,
            direction,
        )
        overlay.setGeometry(self.rect())
        overlay.show()
        overlay.raise_()
        self._overlay = overlay

        anim = QVariantAnimation(self)
        anim.setDuration(d)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(Motion.OUT)
        anim.valueChanged.connect(self._on_anim_value)
        anim.finished.connect(self._on_anim_finished)
        self._anim = anim
        anim.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)

    def _on_anim_value(self, value: Any) -> None:
        if self._overlay is not None:
            self._overlay.progress = float(value)
            self._overlay.update()

    def _on_anim_finished(self) -> None:
        anim = self._anim
        self._anim = None
        if anim is not None:
            try:
                anim.deleteLater()
            except RuntimeError:
                pass
        overlay = self._overlay
        self._overlay = None
        if overlay is not None:
            try:
                overlay.hide()
                overlay.deleteLater()
            except RuntimeError:
                pass

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._overlay is not None or self._anim is not None:
            if event.oldSize().width() != event.size().width():
                self._end_transition()
            elif self._overlay is not None:
                self._overlay.setGeometry(self.rect())
