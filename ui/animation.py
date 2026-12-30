"""Small, consistent motion helpers for floating windows and page transitions."""

from __future__ import annotations

import ctypes
import sys
import weakref
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRect,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

from ui import theme


class Motion:
    FAST = theme.MOTION_FAST
    BASE = theme.MOTION_BASE
    PAGE = 180
    SLOW = theme.MOTION_MAX
    OUT = QEasingCurve.Type.OutCubic
    EMPHASIZED = QEasingCurve.Type.OutQuint
    EXIT = QEasingCurve.Type.InCubic


_reduced_app = False
_reduced_system: bool | None = None
SPI_GETCLIENTAREAANIMATION = 0x1042


def system_prefers_reduced_motion() -> bool:
    """Query the OS animation preference (Windows SPI_GETCLIENTAREAANIMATION)."""
    if sys.platform != "win32":
        return False
    try:
        enabled = wintypes.BOOL(True)
        ok = ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETCLIENTAREAANIMATION,
            0,
            ctypes.byref(enabled),
            0,
        )
        if ok:
            return not bool(enabled.value)
    except Exception:
        pass
    return False


def set_reduced_motion(flag: bool) -> None:
    """Set the app-level reduced-motion preference."""
    global _reduced_app
    _reduced_app = bool(flag)


def reduced_motion() -> bool:
    """Return True if either the app or the OS prefers reduced motion."""
    global _reduced_system
    if _reduced_system is None:
        _reduced_system = system_prefers_reduced_motion()
    return _reduced_app or _reduced_system


def dur(ms: int) -> int:
    """Scale duration to 0 when reduced motion is enabled."""
    return 0 if reduced_motion() else ms


def stop_anim(owner: object, attr: str) -> None:
    """Safely stop a previously attached animation if it is still alive."""
    anim = getattr(owner, attr, None)
    if anim is None:
        return
    setattr(owner, attr, None)
    try:
        anim.stop()
        anim.deleteLater()
    except RuntimeError:
        pass


def fade_in_window(
    window: QWidget,
    *,
    duration: int = Motion.BASE - 30,
    slide: int = 6,
) -> None:
    """Show a floating card with a soft fade and short upward drift."""
    stop_anim(window, "_fade_out_group")
    stop_anim(window, "_fade_group")
    stop_anim(window, "_geo_anim")

    d = dur(duration)
    if d == 0:
        window.setWindowOpacity(1.0)
        window.show()
        window.raise_()
        return

    final_pos: QPoint = window.pos()
    if slide:
        window.move(final_pos.x(), final_pos.y() + slide)
    window.setWindowOpacity(0.0)
    window.show()
    window.raise_()

    fade = QPropertyAnimation(window, b"windowOpacity", window)
    fade.setDuration(d)
    fade.setStartValue(0.0)
    fade.setEndValue(1.0)
    fade.setEasingCurve(Motion.OUT)

    win_ref = weakref.ref(window)
    if slide:
        move = QPropertyAnimation(window, b"pos", window)
        move.setDuration(d)
        move.setStartValue(QPoint(final_pos.x(), final_pos.y() + slide))
        move.setEndValue(final_pos)
        move.setEasingCurve(Motion.OUT)
        group = QParallelAnimationGroup(window)
        group.addAnimation(fade)
        group.addAnimation(move)
        anim_ref = weakref.ref(group)

        def _finish_group() -> None:
            w = win_ref()
            a = anim_ref()
            if w is not None:
                w.setWindowOpacity(1.0)
                if getattr(w, "_fade_group", None) is a:
                    w._fade_group = None  # type: ignore[attr-defined]
            if a is not None:
                try:
                    a.deleteLater()
                except RuntimeError:
                    pass

        group.finished.connect(_finish_group)
        window._fade_group = group  # type: ignore[attr-defined]
        group.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)
    else:
        anim_ref = weakref.ref(fade)

        def _finish_fade() -> None:
            w = win_ref()
            a = anim_ref()
            if w is not None:
                w.setWindowOpacity(1.0)
                if getattr(w, "_fade_group", None) is a:
                    w._fade_group = None  # type: ignore[attr-defined]
            if a is not None:
                try:
                    a.deleteLater()
                except RuntimeError:
                    pass

        fade.finished.connect(_finish_fade)
        window._fade_group = fade  # type: ignore[attr-defined]
        fade.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)


def fade_out_window(
    window: QWidget,
    *,
    duration: int = 100,
    on_finished: Callable[[], None] | None = None,
) -> None:
    """Fade out a floating window smoothly before hiding it."""
    stop_anim(window, "_fade_group")
    stop_anim(window, "_fade_out_group")
    stop_anim(window, "_geo_anim")

    if not window.isVisible():
        if on_finished:
            on_finished()
        return

    d = dur(duration)
    if d == 0:
        window.setWindowOpacity(0.0)
        if on_finished:
            on_finished()
        return

    fade = QPropertyAnimation(window, b"windowOpacity", window)
    fade.setDuration(d)
    fade.setStartValue(float(window.windowOpacity()))
    fade.setEndValue(0.0)
    fade.setEasingCurve(Motion.EXIT)

    win_ref = weakref.ref(window)
    anim_ref = weakref.ref(fade)

    def _finish() -> None:
        w = win_ref()
        a = anim_ref()
        if w is not None and getattr(w, "_fade_out_group", None) is a:
            w._fade_out_group = None  # type: ignore[attr-defined]
        if a is not None:
            try:
                a.deleteLater()
            except RuntimeError:
                pass
        if on_finished:
            on_finished()

    fade.finished.connect(_finish)
    window._fade_out_group = fade  # type: ignore[attr-defined]
    fade.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)


def animate_window_geometry(window: QWidget, target_rect: QRect, *, duration: int = 160) -> None:
    """Smoothly morph a visible floating window to target_rect without blinking."""
    stop_anim(window, "_geo_anim")
    current = window.geometry()
    if current == target_rect:
        return

    d = dur(duration)
    if d == 0:
        window.setGeometry(target_rect)
        return

    anim = QPropertyAnimation(window, b"geometry", window)
    anim.setDuration(d)
    anim.setStartValue(current)
    anim.setEndValue(target_rect)
    anim.setEasingCurve(Motion.OUT)

    win_ref = weakref.ref(window)
    anim_ref = weakref.ref(anim)

    def _clear() -> None:
        w = win_ref()
        a = anim_ref()
        if w is not None and getattr(w, "_geo_anim", None) is a:
            w._geo_anim = None  # type: ignore[attr-defined]
        if a is not None:
            try:
                a.deleteLater()
            except RuntimeError:
                pass

    anim.finished.connect(_clear)
    window._geo_anim = anim  # type: ignore[attr-defined]
    anim.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)


def fade_in_widget(widget: QWidget, *, duration: int = 140, start: float = 0.0) -> None:
    """Fade a child widget in without changing the surrounding layout."""
    stop_anim(widget, "_fade_anim")
    d = dur(duration)
    if d == 0:
        try:
            if widget.graphicsEffect() is not None:
                widget.setGraphicsEffect(None)
        except RuntimeError:
            pass
        return

    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(max(0.0, min(1.0, float(start))))
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(d)
    animation.setStartValue(max(0.0, min(1.0, float(start))))
    animation.setEndValue(1.0)
    animation.setEasingCurve(Motion.OUT)

    widget_ref = weakref.ref(widget)
    effect_ref = weakref.ref(effect)
    anim_ref = weakref.ref(animation)

    def _cleanup() -> None:
        w = widget_ref()
        eff = effect_ref()
        a = anim_ref()
        if w is not None:
            if getattr(w, "_fade_anim", None) is a:
                w._fade_anim = None  # type: ignore[attr-defined]
            try:
                if eff is not None and w.graphicsEffect() is eff:
                    w.setGraphicsEffect(None)
            except RuntimeError:
                pass
        if a is not None:
            try:
                a.deleteLater()
            except RuntimeError:
                pass

    animation.finished.connect(_cleanup)
    widget._fade_anim = animation  # type: ignore[attr-defined]
    animation.start(QAbstractAnimation.DeletionPolicy.KeepWhenStopped)
