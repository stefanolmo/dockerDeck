"""Animated splash: rotating aperture on a grid, title with the accent colour, progress line. Follows theme and accent."""
from __future__ import annotations

import math

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

from . import APP_NAME
from .theme import mix, pal

W, H = 780, 440
CREDITS = "Stefano Ciurleo & Claude Code - 2027"
TAGLINE = "Docker containers · start, stop, autostart, clean delete"
CX, CY, R = W * 0.79, H * 0.5, 100.0


def _ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


class SplashScreen(QWidget):
    finished = Signal()

    def __init__(self, version: str, duration_ms: int = 2600, parent=None):
        super().__init__(parent)
        self.version = version
        self.duration = duration_ms
        self.t = 0.0
        self.setWindowFlags(Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(W, H)
        self._clock = QElapsedTimer()
        self._tick = QTimer(self, interval=16)
        self._tick.timeout.connect(self._advance)

    def start(self) -> None:
        scr = QApplication.primaryScreen()
        if scr is not None:
            g = scr.availableGeometry()
            self.move(g.center().x() - W // 2, g.center().y() - H // 2)
        self.show()
        self.raise_()
        self._clock.start()
        self._tick.start()

    def _advance(self) -> None:
        self.t = float(self._clock.elapsed())
        if self.t >= self.duration:
            self._tick.stop()
            self.close()
            self.finished.emit()
            return
        self.update()

    def set_time(self, ms: float) -> None:
        """Freeze the animation at `ms` (screenshots and tests)."""
        self.t = ms
        self.update()

    def paintEvent(self, _ev) -> None:
        p = pal()
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        k = self.t / self.duration
        # card
        body = QRectF(6, 6, W - 12, H - 12)
        g = QLinearGradient(0, 0, W, H)
        g.setColorAt(0, QColor(p.panel)); g.setColorAt(1, QColor(mix(p.bg, p.acc, 0.10 if p.dark else 0.05)))
        q.setPen(QPen(QColor(p.border), 1.5)); q.setBrush(g)
        q.drawRoundedRect(body, 24, 24)
        clip = QPainterPath(); clip.addRoundedRect(body, 24, 24)
        q.setClipPath(clip)
        # grid
        q.setPen(QPen(QColor(mix(p.panel, p.acc, 0.12)), 1))
        for x in range(420, W, 90):
            q.drawLine(x, 0, x, H)
        for y in range(70, H, 80):
            q.drawLine(380, y, W, y)
        # glow + rings
        glow = QRadialGradient(QPointF(CX, CY), R * 1.5)
        glow.setColorAt(0, QColor(self._a(p.acc, 70 if p.dark else 50))); glow.setColorAt(1, QColor(self._a(p.acc, 0)))
        q.setPen(Qt.NoPen); q.setBrush(glow); q.drawEllipse(QPointF(CX, CY), R * 1.5, R * 1.5)
        open_ = _ease(k * 1.6)
        q.setBrush(QColor(mix(p.card, p.bg, 0.4))); q.setPen(QPen(QColor(p.border), 3))
        q.drawEllipse(QPointF(CX, CY), R, R)
        q.setBrush(Qt.NoBrush); q.setPen(QPen(QColor(p.acc), 4)); q.drawEllipse(QPointF(CX, CY), R * 0.82, R * 0.82)
        # aperture blades
        q.save(); q.translate(CX, CY); q.rotate(self.t * 0.03)
        n, inner = 6, R * (0.62 - 0.40 * (1 - open_))
        for i in range(n):
            q.save(); q.rotate(i * 360 / n)
            path = QPainterPath(QPointF(inner * 0.4, -R * 0.1))
            path.lineTo(R * 0.74, -R * 0.42); path.lineTo(R * 0.74, R * 0.08); path.closeSubpath()
            q.setBrush(QColor(mix(p.card, p.acc, 0.12))); q.setPen(QPen(QColor(p.border), 1.5)); q.drawPath(path)
            q.restore()
        q.restore()
        core = QRadialGradient(QPointF(CX, CY), R * 0.5)
        core.setColorAt(0, QColor(mix(p.acc, "#ffffff", 0.55))); core.setColorAt(1, QColor(p.acc))
        q.setPen(Qt.NoPen); q.setBrush(core); q.drawEllipse(QPointF(CX, CY), R * 0.4 * open_, R * 0.4 * open_)
        # focus brackets
        q.setPen(QPen(QColor(p.warn), 3)); a = R * 1.3
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x, y = CX + sx * a, CY + sy * a
            q.drawLine(QPointF(x, y), QPointF(x - sx * 24, y)); q.drawLine(QPointF(x, y), QPointF(x, y - sy * 24))
        # text
        q.setClipping(False)
        f = QFont(q.font()); f.setPixelSize(58); f.setWeight(QFont.Black)
        q.setFont(f)
        first, rest = APP_NAME[:-4], APP_NAME[-4:]            # "docker" + accented "Deck"
        q.setPen(QColor(p.text)); q.drawText(60, 232, first)
        off = q.fontMetrics().horizontalAdvance(first)
        q.setPen(QColor(p.acct)); q.drawText(60 + off, 232, rest)
        q.setPen(Qt.NoPen); q.setBrush(QColor(p.acc)); q.drawRoundedRect(QRectF(60, 250, 200 * _ease(k * 2), 4), 2, 2)
        f.setPixelSize(17); f.setWeight(QFont.Normal); q.setFont(f); q.setPen(QColor(p.muted)); q.drawText(60, 296, CREDITS)
        f.setPixelSize(15); f.setWeight(QFont.Bold); q.setFont(f); q.setPen(QColor(p.acct)); q.drawText(60, 326, f"Version {self.version}")
        f.setPixelSize(13); f.setWeight(QFont.Normal); q.setFont(f); q.setPen(QColor(p.muted)); q.drawText(60, H - 36, TAGLINE)
        q.setPen(Qt.NoPen); q.setBrush(QColor(p.border)); q.drawRoundedRect(QRectF(60, H - 22, W - 120, 3), 1.5, 1.5)
        q.setBrush(QColor(p.acc)); q.drawRoundedRect(QRectF(60, H - 22, (W - 120) * min(k, 1.0), 3), 1.5, 1.5)

    @staticmethod
    def _a(col: str, alpha: int) -> str:
        c = QColor(col); c.setAlpha(alpha)
        return c.name(QColor.HexArgb)
