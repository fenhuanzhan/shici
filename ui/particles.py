"""Subtle ambient particles, celebration bursts, and pixel-level dissolve effects.

The visual language is paper dust: tiny warm specks that drift slowly behind
the content cards, plus crisp particle bursts and a 60fps pixel-disintegration
overlay ("Thanos snap" dust, mist vaporize, and shatter drop) for review cards.
"""

from __future__ import annotations

import math
import random
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from ui import theme


class AmbientParticles(QWidget):
    """A transparent, mouse-through dust layer for page backgrounds."""

    def __init__(self, parent: QWidget | None = None, count: int = 34):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._count = max(0, count)
        self._enabled = True
        self._particles: list[dict[str, float]] = []
        self._seeded_size = (0, 0)
        self._timer = QTimer(self)
        self._timer.setInterval(42)
        self._timer.timeout.connect(self._step)
        self._seed()

    def _seed(self) -> None:
        self._particles.clear()
        width = max(1, self.width())
        height = max(1, self.height())
        palette = (theme.ACCENT, theme.MOSS, "#B48A5A")
        for _ in range(self._count):
            self._particles.append(
                {
                    "x": random.uniform(0, width),
                    "y": random.uniform(0, height),
                    "r": random.uniform(0.7, 1.8),
                    "speed": random.uniform(0.06, 0.18),
                    "phase": random.uniform(0, math.tau),
                    "twinkle": random.uniform(0.012, 0.028),
                    "alpha": random.uniform(0.16, 0.38),
                    "color": random.choice(palette),
                    "sparkle": random.random() < 0.16,
                }
            )
        self._seeded_size = (width, height)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        width, height = max(1, self.width()), max(1, self.height())
        old_width, old_height = self._seeded_size
        if width > 20 and height > 20 and (
            abs(width - old_width) > 32 or abs(height - old_height) > 32
        ):
            self._seed()
            return
        for particle in self._particles:
            particle["x"] = min(particle["x"], width)
            particle["y"] = min(particle["y"], height)

    def set_enabled(self, flag: bool) -> None:
        enabled = bool(flag)
        if self._enabled == enabled:
            return
        self._enabled = enabled
        if not enabled:
            self._timer.stop()
            self._particles.clear()
            self.update()
        else:
            self._seed()
            if self.isVisible():
                self._timer.start()
            self.update()

    @staticmethod
    def _particle_rect(particle: dict[str, float]) -> QRect:
        r = particle["r"]
        margin = r * 3.2 + 2.0
        if particle.get("sparkle"):
            margin = max(margin, r * 2.8 + 2.0)
        return QRectF(
            particle["x"] - margin,
            particle["y"] - margin,
            2.0 * margin,
            2.0 * margin,
        ).toAlignedRect()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._enabled:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def _step(self) -> None:
        if not self._enabled or not self._particles:
            return
        width = max(1, self.width())
        height = max(1, self.height())
        region = QRegion()
        for particle in self._particles:
            region = region.united(self._particle_rect(particle))
            particle["phase"] += particle["twinkle"]
            particle["x"] += math.sin(particle["phase"]) * 0.18
            particle["y"] -= particle["speed"]
            if particle["y"] < -8:
                particle["y"] = height + 8
                particle["x"] = random.uniform(0, width)
            if particle["x"] < -8:
                particle["x"] = width + 8
            elif particle["x"] > width + 8:
                particle["x"] = -8
            region = region.united(self._particle_rect(particle))
        if not region.isEmpty():
            self.update(region)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._particles:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for particle in self._particles:
            pulse = 0.58 + 0.42 * math.sin(particle["phase"])
            alpha = int(255 * particle["alpha"] * pulse)
            if alpha <= 0:
                continue
            color = QColor(particle["color"])
            color.setAlpha(alpha)
            painter.setBrush(color)
            radius = particle["r"]
            painter.drawEllipse(QPointF(particle["x"], particle["y"]), radius, radius)
            halo = QColor(color)
            halo.setAlpha(max(0, alpha // 6))
            painter.setBrush(halo)
            painter.drawEllipse(
                QPointF(particle["x"], particle["y"]),
                radius * 3.2,
                radius * 3.2,
            )
            if particle["sparkle"]:
                pen = QPen(color)
                pen.setWidthF(0.8)
                painter.setPen(pen)
                arm = radius * 2.8
                x, y = particle["x"], particle["y"]
                painter.drawLine(QPointF(x - arm, y), QPointF(x + arm, y))
                painter.drawLine(QPointF(x, y - arm), QPointF(x, y + arm))
                painter.setPen(Qt.PenStyle.NoPen)


class ParticleBurst(QWidget):
    """A vivid short-lived sparkle burst used when a word is saved or rated."""

    _PALETTES = {
        "save": (theme.ACCENT, theme.ACCENT_DARK, theme.MOSS, "#D7A86E", theme.CREAM),
        "know": (theme.MOSS, "#4E7B61", "#D7A86E", "#E8C98D", theme.CREAM),
        "fuzzy": ("#C68A3E", "#DFB373", "#D8CDBA", "#EDE4D4", "#FAF5EA"),
        "forgot": (theme.DANGER, "#C05A48", "#8B4235", "#D7A86E", "#F5E3DB"),
    }

    def __init__(self, parent: QWidget, center: QPoint, count: int = 24, style: str = "save"):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setGeometry(parent.rect())
        parent.installEventFilter(self)
        self._center = QPointF(center)
        self._style = style if style in self._PALETTES else "save"
        self._particles: list[dict[str, float]] = []
        colors = self._PALETTES[self._style]
        for index in range(count):
            angle = (math.tau / max(1, count)) * index + random.uniform(-0.2, 0.2)
            if self._style == "know":
                speed = random.uniform(2.0, 5.2)
                vx = math.cos(angle) * speed * 0.78
                vy = math.sin(angle) * speed * 0.55 - random.uniform(1.8, 3.4)
                gravity = 0.02
                drag = 0.985
                max_life = random.uniform(0.5, 0.82)
            elif self._style == "fuzzy":
                speed = random.uniform(1.2, 3.2)
                vx = math.cos(angle) * speed * 1.25 + random.uniform(-0.5, 0.5)
                vy = math.sin(angle) * speed * 0.45 - 0.3
                gravity = 0.0
                drag = 0.988
                max_life = random.uniform(0.55, 0.85)
            elif self._style == "forgot":
                speed = random.uniform(1.6, 4.2)
                vx = math.cos(angle) * speed * 0.85
                vy = math.sin(angle) * speed * 0.55 + random.uniform(0.4, 1.4)
                gravity = 0.18
                drag = 0.965
                max_life = random.uniform(0.45, 0.72)
            else:
                speed = random.uniform(2.6, 6.4)
                vx = math.cos(angle) * speed
                vy = math.sin(angle) * speed - 1.6
                gravity = 0.11
                drag = 0.975
                max_life = random.uniform(0.5, 0.85)
            self._particles.append(
                {
                    "x": self._center.x(),
                    "y": self._center.y(),
                    "vx": vx,
                    "vy": vy,
                    "gravity": gravity,
                    "drag": drag,
                    "life": 0.0,
                    "max_life": max_life,
                    "size": random.uniform(2.0, 4.2),
                    "color": random.choice(colors),
                }
            )
        self._elapsed = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)
        self._timer.start()
        self.show()
        self.raise_()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self.parent() and event.type() == QEvent.Type.Resize:
            parent_widget = self.parentWidget()
            if parent_widget is not None:
                self.setGeometry(parent_widget.rect())
        return super().eventFilter(watched, event)

    def _step(self) -> None:
        self._elapsed += 0.016
        for particle in self._particles:
            particle["life"] += 0.016
            particle["x"] += particle["vx"]
            particle["y"] += particle["vy"]
            particle["vy"] += particle["gravity"]
            particle["vx"] *= particle["drag"]
        if self._elapsed > 0.92:
            self._timer.stop()
            parent_widget = self.parentWidget()
            if parent_widget is not None:
                try:
                    parent_widget.removeEventFilter(self)
                except RuntimeError:
                    pass
            self.deleteLater()
            return
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for particle in self._particles:
            progress = min(1.0, particle["life"] / particle["max_life"])
            alpha = int(255 * (1.0 - progress) ** 1.8)
            if alpha <= 0:
                continue
            r = particle["size"] * (1.0 - progress * 0.35)
            halo = QColor(particle["color"])
            halo.setAlpha(max(0, alpha // 4))
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(particle["x"], particle["y"]), r * 2.1, r * 2.1)

            color = QColor(particle["color"])
            color.setAlpha(alpha)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(particle["x"], particle["y"]), r, r)


def burst(parent: QWidget, center: QPoint, count: int = 24, style: str = "save") -> None:
    ParticleBurst(parent, center, count=count, style=style)


# --------------------------------------------------------------------------- pixel-level dissolve overlay


def _capture_transparent(widget: QWidget) -> QPixmap:
    size = widget.size()
    if size.isEmpty():
        return QPixmap()
    dpr = max(1.0, float(widget.devicePixelRatioF() or 1.0))
    pixmap = QPixmap(int(round(size.width() * dpr)), int(round(size.height() * dpr)))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    widget.render(pixmap)
    return pixmap


def _blend_color(base: QColor, accent: QColor, ratio: float) -> QColor:
    inv = 1.0 - ratio
    return QColor(
        int(base.red() * inv + accent.red() * ratio),
        int(base.green() * inv + accent.green() * ratio),
        int(base.blue() * inv + accent.blue() * ratio),
        base.alpha(),
    )


class DissolveOverlay(QWidget):
    """Independent mouse-through overlay rendering pixel disintegration effects.

    Supports three distinct visual modes matching review ratings:
    - ``know``: Thanos-snap disintegration (pixel cells erode left-to-right into windblown ash)
    - ``fuzzy``: Mist vaporize (soft blurred ghost trails + warm drifting fog particles)
    - ``forgot``: Tremble & shatter drop (brief shake then gravity-pulled rotating shards)
    """

    _active_overlays: list["DissolveOverlay"] = []
    _quit_hooked = False

    def __init__(
        self,
        pixmap: QPixmap,
        origin_rect: QRect,
        rating: str,
        *,
        local_parent: QWidget | None = None,
    ):
        super().__init__(local_parent)
        self._rating = rating if rating in {"know", "fuzzy", "forgot"} else "know"
        self._pad_left = 90
        self._pad_top = 150
        self._pad_right = 210
        self._pad_bottom = 120
        self._card_offset = QPointF(self._pad_left, self._pad_top)
        self._card_size = origin_rect.size()
        self._elapsed = 0.0
        self._max_duration = 1.35

        if local_parent is None:
            self.setWindowFlags(
                Qt.WindowType.Tool
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.WindowTransparentForInput
            )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        overlay_rect = QRect(
            origin_rect.x() - self._pad_left,
            origin_rect.y() - self._pad_top,
            origin_rect.width() + self._pad_left + self._pad_right,
            origin_rect.height() + self._pad_top + self._pad_bottom,
        )
        self.setGeometry(overlay_rect)

        # Effect states
        self._snap_pixmap = QPixmap()
        self._erode_cells: list[dict[str, Any]] = []
        self._erode_cursor = 0
        self._dust: list[dict[str, Any]] = []

        self._mist_pixmap = QPixmap()
        self._mist_dir = 1.0
        self._mist_puffs: list[dict[str, Any]] = []

        self._shatter_pixmap = QPixmap()
        self._shards: list[dict[str, Any]] = []
        self._shard_crumbs: list[dict[str, Any]] = []
        self._shatter_broken = False

        if self._rating == "know":
            self._init_thanos_snap(pixmap)
        elif self._rating == "fuzzy":
            self._init_mist_dissolve(pixmap, origin_rect)
        else:
            self._init_shatter_drop(pixmap)

        DissolveOverlay._register_overlay(self)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)
        self._timer.start()
        self.show()
        self.raise_()

    @classmethod
    def _register_overlay(cls, overlay: "DissolveOverlay") -> None:
        cls._active_overlays.append(overlay)
        overlay.destroyed.connect(
            lambda _obj=None, ov=overlay: cls._active_overlays.remove(ov)
            if ov in cls._active_overlays
            else None
        )
        if not cls._quit_hooked:
            app = QApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(cls.cleanup_all)
                cls._quit_hooked = True

    @classmethod
    def cleanup_all(cls) -> None:
        for overlay in list(cls._active_overlays):
            try:
                overlay._stop_and_close()
            except RuntimeError:
                pass
        cls._active_overlays.clear()

    def _stop_and_close(self) -> None:
        if self in DissolveOverlay._active_overlays:
            DissolveOverlay._active_overlays.remove(self)
        try:
            if hasattr(self, "_timer") and self._timer.isActive():
                self._timer.stop()
            self.close()
        except RuntimeError:
            pass

    # ------------------------------------------------------------------ 1. Thanos Snap ("know")
    def _init_thanos_snap(self, pixmap: QPixmap) -> None:
        self._snap_pixmap = pixmap.copy()
        self._max_duration = 1.38
        w = self._card_size.width()
        h = self._card_size.height()
        dpr = max(1.0, float(pixmap.devicePixelRatioF() or 1.0))
        img = pixmap.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        iw, ih = img.width(), img.height()

        area = max(1, w * h)
        cell = max(5, min(14, int(math.sqrt(area / 420))))
        moss = QColor(theme.MOSS)
        gold = QColor("#D7A86E")

        cells: list[dict[str, Any]] = []
        for y in range(0, h, cell):
            ch = min(cell, h - y)
            for x in range(0, w, cell):
                cw = min(cell, w - x)
                sx = min(iw - 1, max(0, int((x + cw * 0.5) * dpr)))
                sy = min(ih - 1, max(0, int((y + ch * 0.5) * dpr)))
                px = img.pixelColor(sx, sy)
                if px.alpha() < 28:
                    continue
                # Diagonal left-to-right erosion front + organic jitter
                nx = x / max(1, w)
                ny = y / max(1, h)
                trigger = (nx * 0.72 + (1.0 - ny) * 0.16) * 0.44 + random.uniform(0.0, 0.11)
                tint = moss if random.random() < 0.55 else gold
                dust_color = _blend_color(px, tint, 0.34)
                cells.append(
                    {
                        "x": x,
                        "y": y,
                        "w": cw,
                        "h": ch,
                        "trigger": trigger,
                        "color": dust_color,
                    }
                )
        cells.sort(key=lambda item: item["trigger"])
        self._erode_cells = cells
        self._erode_cursor = 0

    def _step_snap(self, dt: float) -> None:
        if self._erode_cursor < len(self._erode_cells) and not self._snap_pixmap.isNull():
            painter = QPainter(self._snap_pixmap)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            ox = self._card_offset.x()
            oy = self._card_offset.y()
            while (
                self._erode_cursor < len(self._erode_cells)
                and self._erode_cells[self._erode_cursor]["trigger"] <= self._elapsed
            ):
                cell = self._erode_cells[self._erode_cursor]
                self._erode_cursor += 1
                painter.fillRect(cell["x"], cell["y"], cell["w"], cell["h"], Qt.GlobalColor.transparent)
                # Spawn 1-2 ash specks per eroded cell (cap total dust around 900 for smooth 60fps)
                if len(self._dust) < 900:
                    specks = 2 if len(self._erode_cells) < 350 else 1
                    for _ in range(specks):
                        self._dust.append(
                            {
                                "x": ox + cell["x"] + random.uniform(0, cell["w"]),
                                "y": oy + cell["y"] + random.uniform(0, cell["h"]),
                                "vx": random.uniform(35.0, 95.0),
                                "vy": random.uniform(-85.0, -25.0),
                                "ax": random.uniform(55.0, 125.0),
                                "ay": random.uniform(-65.0, -20.0),
                                "phase": random.uniform(0, math.tau),
                                "freq": random.uniform(6.0, 11.0),
                                "amp": random.uniform(16.0, 38.0),
                                "life": 0.0,
                                "max_life": random.uniform(0.55, 0.92),
                                "size": random.uniform(1.8, 3.8),
                                "color": cell["color"],
                            }
                        )
            painter.end()

        alive: list[dict[str, Any]] = []
        for p in self._dust:
            p["life"] += dt
            if p["life"] >= p["max_life"]:
                continue
            p["vx"] += p["ax"] * dt
            p["vy"] += p["ay"] * dt
            p["phase"] += p["freq"] * dt
            p["x"] += p["vx"] * dt
            p["y"] += (p["vy"] + math.sin(p["phase"]) * p["amp"]) * dt
            alive.append(p)
        self._dust = alive

    def _paint_snap(self, painter: QPainter) -> None:
        if self._erode_cursor < len(self._erode_cells) and not self._snap_pixmap.isNull():
            painter.drawPixmap(self._card_offset.toPoint(), self._snap_pixmap)
        painter.setPen(Qt.PenStyle.NoPen)
        for p in self._dust:
            progress = min(1.0, p["life"] / p["max_life"])
            alpha = int(245 * (1.0 - progress) ** 1.35)
            if alpha <= 0:
                continue
            r = p["size"] * (1.0 - progress * 0.45)
            c = QColor(p["color"])
            c.setAlpha(alpha)
            painter.setBrush(c)
            painter.drawEllipse(QPointF(p["x"], p["y"]), r, r)

    # ------------------------------------------------------------------ 2. Mist Vaporize ("fuzzy")
    def _init_mist_dissolve(self, pixmap: QPixmap, origin_rect: QRect) -> None:
        self._mist_pixmap = pixmap
        self._max_duration = 0.88
        screen = QGuiApplication.screenAt(origin_rect.center()) or QGuiApplication.primaryScreen()
        self._mist_dir = 1.0
        if screen and origin_rect.center().x() < screen.availableGeometry().center().x():
            self._mist_dir = -1.0

        w = self._card_size.width()
        h = self._card_size.height()
        ox = self._card_offset.x()
        oy = self._card_offset.y()
        palette = ("#C68A3E", "#DFB373", "#E6D8C2", "#FAF5EA")
        puff_count = 76 if w < 280 else 105
        for _ in range(puff_count):
            self._mist_puffs.append(
                {
                    "x": ox + random.uniform(w * 0.08, w * 0.92),
                    "y": oy + random.uniform(h * 0.1, h * 0.9),
                    "vx": self._mist_dir * random.uniform(28.0, 92.0) + random.uniform(-14.0, 14.0),
                    "vy": random.uniform(-24.0, 10.0),
                    "phase": random.uniform(0, math.tau),
                    "life": -random.uniform(0.0, 0.18),
                    "max_life": random.uniform(0.55, 0.82),
                    "size": random.uniform(3.2, 8.5),
                    "color": random.choice(palette),
                }
            )

    def _step_mist(self, dt: float) -> None:
        for p in self._mist_puffs:
            p["life"] += dt
            if p["life"] < 0:
                continue
            p["phase"] += 5.0 * dt
            p["x"] += p["vx"] * dt
            p["y"] += (p["vy"] + math.sin(p["phase"]) * 12.0) * dt
            p["vx"] *= 0.985

    def _paint_mist(self, painter: QPainter) -> None:
        t = min(1.0, self._elapsed / 0.48)
        if t < 1.0 and not self._mist_pixmap.isNull():
            # Three soft ghost trails drifting horizontally with subtle scale expansion
            for layer, (lag, alpha_scale, scale_extra) in enumerate(
                ((0.0, 0.72, 0.03), (0.35, 0.38, 0.06), (0.7, 0.2, 0.09))
            ):
                opacity = max(0.0, (1.0 - t) ** 1.4 * alpha_scale)
                if opacity <= 0.01:
                    continue
                drift = self._mist_dir * (t * 48.0 + lag * 18.0)
                scale = 1.0 + t * scale_extra
                cx = self._card_offset.x() + self._card_size.width() * 0.5 + drift
                cy = self._card_offset.y() + self._card_size.height() * 0.5 - t * 6.0
                painter.save()
                painter.setOpacity(opacity)
                painter.translate(cx, cy)
                painter.scale(scale, scale)
                painter.drawPixmap(
                    int(-self._card_size.width() * 0.5),
                    int(-self._card_size.height() * 0.5),
                    self._mist_pixmap,
                )
                painter.restore()

        painter.setPen(Qt.PenStyle.NoPen)
        for p in self._mist_puffs:
            if p["life"] < 0 or p["life"] >= p["max_life"]:
                continue
            progress = p["life"] / p["max_life"]
            fade_in = min(1.0, progress / 0.22)
            fade_out = (1.0 - progress) ** 1.5
            alpha = int(165 * fade_in * fade_out)
            if alpha <= 0:
                continue
            r = p["size"] * (0.75 + progress * 0.85)
            halo = QColor(p["color"])
            halo.setAlpha(max(0, alpha // 3))
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(p["x"], p["y"]), r * 1.9, r * 1.9)
            core = QColor(p["color"])
            core.setAlpha(alpha)
            painter.setBrush(core)
            painter.drawEllipse(QPointF(p["x"], p["y"]), r, r)

    # ------------------------------------------------------------------ 3. Shake & Shatter ("forgot")
    def _init_shatter_drop(self, pixmap: QPixmap) -> None:
        self._shatter_pixmap = pixmap
        self._max_duration = 0.86
        self._shatter_broken = False

    def _trigger_shatter(self) -> None:
        self._shatter_broken = True
        w = self._card_size.width()
        h = self._card_size.height()
        dpr = max(1.0, float(self._shatter_pixmap.devicePixelRatioF() or 1.0))
        cols = 6 if w < 280 else 8
        rows = 4 if h < 160 else 5
        cw = max(12, w // cols)
        ch = max(12, h // rows)
        ox = self._card_offset.x()
        oy = self._card_offset.y()
        for r in range(rows):
            y = r * ch
            sh = (h - y) if r == rows - 1 else ch
            for c in range(cols):
                x = c * cw
                sw = (w - x) if c == cols - 1 else cw
                src = QRect(
                    int(round(x * dpr)),
                    int(round(y * dpr)),
                    max(1, int(round(sw * dpr))),
                    max(1, int(round(sh * dpr))),
                )
                piece = self._shatter_pixmap.copy(src)
                piece.setDevicePixelRatio(dpr)
                center_bias = (x + sw * 0.5 - w * 0.5) / max(1.0, w * 0.5)
                self._shards.append(
                    {
                        "pixmap": piece,
                        "x": ox + x + sw * 0.5,
                        "y": oy + y + sh * 0.5,
                        "w": sw,
                        "h": sh,
                        "vx": center_bias * random.uniform(25.0, 75.0) + random.uniform(-22.0, 22.0),
                        "vy": random.uniform(-35.0, 35.0) + (r * 12.0),
                        "angle": 0.0,
                        "v_angle": random.uniform(-240.0, 240.0),
                    }
                )
        crumb_colors = (theme.DANGER, "#C05A48", "#8B4235", "#D7A86E")
        for _ in range(36):
            self._shard_crumbs.append(
                {
                    "x": ox + random.uniform(w * 0.1, w * 0.9),
                    "y": oy + random.uniform(h * 0.15, h * 0.85),
                    "vx": random.uniform(-70.0, 70.0),
                    "vy": random.uniform(-40.0, 45.0),
                    "size": random.uniform(2.0, 4.0),
                    "color": random.choice(crumb_colors),
                }
            )

    def _step_shatter(self, dt: float) -> None:
        if self._elapsed >= 0.16 and not self._shatter_broken:
            self._trigger_shatter()
        if not self._shatter_broken:
            return
        gravity = 480.0
        for s in self._shards:
            s["vy"] += gravity * dt
            s["x"] += s["vx"] * dt
            s["y"] += s["vy"] * dt
            s["angle"] += s["v_angle"] * dt
        for c in self._shard_crumbs:
            c["vy"] += gravity * 0.85 * dt
            c["x"] += c["vx"] * dt
            c["y"] += c["vy"] * dt

    def _paint_shatter(self, painter: QPainter) -> None:
        if not self._shatter_broken:
            if not self._shatter_pixmap.isNull():
                # Quick horizontal tremble before shattering
                shake_x = math.sin(self._elapsed * 78.0) * 8.0 * (1.0 - self._elapsed / 0.18)
                painter.drawPixmap(
                    QPointF(self._card_offset.x() + shake_x, self._card_offset.y()),
                    self._shatter_pixmap,
                )
            return

        fall_t = min(1.0, max(0.0, (self._elapsed - 0.16) / 0.68))
        opacity = max(0.0, (1.0 - fall_t) ** 1.35)
        if opacity <= 0.01:
            return
        for s in self._shards:
            painter.save()
            painter.setOpacity(opacity)
            painter.translate(s["x"], s["y"])
            painter.rotate(s["angle"])
            painter.drawPixmap(int(-s["w"] * 0.5), int(-s["h"] * 0.5), s["pixmap"])
            painter.restore()

        painter.setPen(Qt.PenStyle.NoPen)
        alpha = int(230 * opacity)
        for c in self._shard_crumbs:
            color = QColor(c["color"])
            color.setAlpha(alpha)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(c["x"], c["y"]), c["size"], c["size"])

    # ------------------------------------------------------------------ loop
    def _step(self) -> None:
        dt = 0.016
        self._elapsed += dt
        if self._rating == "know":
            self._step_snap(dt)
        elif self._rating == "fuzzy":
            self._step_mist(dt)
        else:
            self._step_shatter(dt)

        if self._elapsed >= self._max_duration:
            self._stop_and_close()
            return
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self._rating == "know":
            self._paint_snap(painter)
        elif self._rating == "fuzzy":
            self._paint_mist(painter)
        else:
            self._paint_shatter(painter)
        painter.end()


def dissolve_widget(
    widget: QWidget,
    rating: str,
    *,
    local_parent: QWidget | None = None,
) -> DissolveOverlay | None:
    """Capture ``widget`` and play a pixel-disintegration effect over its position."""
    if not widget.isVisible() or widget.size().isEmpty():
        return None
    pixmap = _capture_transparent(widget)
    if pixmap.isNull():
        return None
    if local_parent is not None:
        top_left = widget.mapTo(local_parent, QPoint(0, 0))
        origin_rect = QRect(top_left, widget.size())
    else:
        origin_rect = widget.frameGeometry()
    return DissolveOverlay(pixmap, origin_rect, rating, local_parent=local_parent)
