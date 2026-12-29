"""A soft glow around the edges of the screen when a task reaches its estimate.

The bird is easy to miss with headphones off or the volume down, and a sound
that can't be missed is exactly what etime stopped doing. So the screen says it
too: the edges warm up to amber and fade again, twice, like two slow breaths.
It sits in peripheral vision -- the middle of the screen, where the work is,
stays clear -- and it lets every click through and never takes focus.

The same glow in green, with no sound at all, marks the moment a task passes
its ambitious time.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QAbstractAnimation, QEasingCurve, QObject, QVariantAnimation
from PyQt6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter, QPaintEvent, QScreen

from config import COLOR_GLOW, GLOW_DEPTH_FRACTION, GLOW_DURATION_MS, GLOW_MAX_ALPHA
from screen_layer import ScreenLayer

# Brightness over the pulse, as (share of the duration, share of full glow):
# up, most of the way down, up again, out.
BREATHS: tuple[tuple[float, float], ...] = (
    (0.0, 0.0), (0.22, 1.0), (0.48, 0.25), (0.70, 1.0), (1.0, 0.0),
)


class EdgeGlow(ScreenLayer):
    """One screen's glow, in one colour. Starts invisible; ScreenGlow fades it."""

    def __init__(self, *, screen: QScreen, color: str):
        super().__init__(screen=screen)
        self._color = color
        self.setWindowOpacity(0.0)

    def paintEvent(self, event: QPaintEvent) -> None:
        width, height = self.width(), self.height()
        depth = round(min(width, height) * GLOW_DEPTH_FRACTION)
        edge = QColor(self._color)
        edge.setAlpha(GLOW_MAX_ALPHA)
        mid = QColor(self._color)
        mid.setAlpha(GLOW_MAX_ALPHA // 4)
        clear = QColor(self._color)
        clear.setAlpha(0)

        painter = QPainter(self)
        # (band x, y, w, h) and the gradient's (from, to) running edge -> inward.
        bands = (
            ((0, 0, width, depth), (0, 0, 0, depth)),                       # top
            ((0, height - depth, width, depth), (0, height, 0, height - depth)),  # bottom
            ((0, 0, depth, height), (0, 0, depth, 0)),                      # left
            ((width - depth, 0, depth, height), (width, 0, width - depth, 0)),    # right
        )
        for rect, (x1, y1, x2, y2) in bands:
            gradient = QLinearGradient(x1, y1, x2, y2)
            gradient.setColorAt(0.0, edge)
            gradient.setColorAt(0.4, mid)   # falls off fast, then trails
            gradient.setColorAt(1.0, clear)
            painter.fillRect(*rect, gradient)
        painter.end()


class ScreenGlow(QObject):
    """Pulses an EdgeGlow on every screen. Call ``pulse()``; it cleans up after itself."""

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._windows: list[EdgeGlow] = []
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(GLOW_DURATION_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.Linear)
        for position, brightness in BREATHS:
            self._animation.setKeyValueAt(position, brightness)
        self._animation.valueChanged.connect(self._set_brightness)
        self._animation.finished.connect(self._clear)

    @property
    def is_pulsing(self) -> bool:
        return self._animation.state() == QAbstractAnimation.State.Running

    def pulse(self, *, color: str = COLOR_GLOW) -> None:
        """Glow on every screen attached right now. A pulse already running starts over."""
        self._animation.stop()
        self._clear()
        # Built fresh each time: screens come and go between pulses.
        self._windows = [EdgeGlow(screen=screen, color=color)
                         for screen in QGuiApplication.screens()]
        for window in self._windows:
            window.show()
        self._animation.start()

    def _set_brightness(self, value: float) -> None:
        for window in self._windows:
            window.setWindowOpacity(float(value))

    def _clear(self) -> None:
        for window in self._windows:
            window.close()
            window.deleteLater()
        self._windows = []
