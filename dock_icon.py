"""etime's Dock icon: a pixel-art alarm clock with your face for a dial.

Without this the Dock shows the Python launcher's rocket. The icon is drawn
here rather than shipped as a file, because it is alive in two small ways: the
hands show the actual time, and the face is whichever portrait the chill footer
is showing, so the two change together.

Everything is drawn on a 64 x 64 grid with hard edges and then blown up, so
each cell lands as one chunky square -- about a pixel each at Dock size.
"""

from __future__ import annotations

import math
from datetime import datetime
from pathlib import Path
from typing import Optional

from AppKit import NSApplication, NSData, NSImage
from PyQt6.QtCore import QBuffer, QIODevice, QObject, QPointF, QRectF, QTimer, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

GRID = 64            # cells across the icon
ICON_SIZE = 1024     # pixels across the finished image
CHECK_SECONDS = 20   # how often to see whether the minute has changed

# The clock, in grid cells.
CENTER = QPointF(32.0, 35.0)
BODY_RADIUS = 25.0
DIAL_RADIUS = 20.0
TICK_RADIUS = 22.5
HOUR_HAND = 10.0
MINUTE_HAND = 16.0

COLOR_BODY = "#5A3E2B"     # Dark walnut case
COLOR_BELL = "#F4B45F"     # Amber, same as the screen glow
COLOR_BELL_EDGE = "#B5633C"
COLOR_TICK = "#F7EBD0"
COLOR_DIAL = "#F3E7CC"     # Parchment, when there is no portrait to show
COLOR_HAND = "#FFF8E7"
COLOR_HAND_EDGE = "#2E2A24"


def _hand(*, painter: QPainter, angle_turns: float, length: float) -> None:
    """One hand from the centre, cream with a dark edge so it reads over any face."""
    angle = 2 * math.pi * angle_turns
    tip = QPointF(CENTER.x() + length * math.sin(angle), CENTER.y() - length * math.cos(angle))
    for color, width in ((COLOR_HAND_EDGE, 4.0), (COLOR_HAND, 2.0)):
        pen = QPen(QColor(color), width)
        pen.setCapStyle(Qt.PenCapStyle.SquareCap)
        painter.setPen(pen)
        painter.drawLine(CENTER, tip)


def render_icon(*, face: Optional[QImage], hour: int, minute: int) -> QImage:
    """The icon at ``hour``:``minute``, with ``face`` in the dial (plain parchment if None)."""
    small = QImage(GRID, GRID, QImage.Format.Format_ARGB32_Premultiplied)
    small.fill(Qt.GlobalColor.transparent)
    painter = QPainter(small)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setPen(Qt.PenStyle.NoPen)

    # Feet, then bells and the hammer between them -- all partly behind the case.
    painter.setBrush(QColor(COLOR_BODY))
    for x in (13.0, 47.0):
        painter.drawRect(QRectF(x, 56.0, 4.0, 6.0))
    painter.drawRect(QRectF(30.0, 5.0, 4.0, 8.0))
    painter.drawRect(QRectF(28.0, 3.0, 8.0, 3.0))
    for x in (17.0, 47.0):
        painter.setBrush(QColor(COLOR_BELL_EDGE))
        painter.drawEllipse(QPointF(x, 13.0), 9.0, 9.0)
        painter.setBrush(QColor(COLOR_BELL))
        painter.drawEllipse(QPointF(x, 13.0), 7.0, 7.0)

    # The case, and the hour marks on its rim.
    painter.setBrush(QColor(COLOR_BODY))
    painter.drawEllipse(CENTER, BODY_RADIUS, BODY_RADIUS)
    painter.setBrush(QColor(COLOR_TICK))
    for mark in range(12):
        angle = 2 * math.pi * mark / 12
        size = 2.0 if mark % 3 == 0 else 1.0
        x = CENTER.x() + TICK_RADIUS * math.sin(angle) - size / 2
        y = CENTER.y() - TICK_RADIUS * math.cos(angle) - size / 2
        painter.drawRect(QRectF(round(x), round(y), size, size))

    # The dial: the portrait, cut to a circle.
    dial = QPainterPath()
    dial.addEllipse(CENTER, DIAL_RADIUS, DIAL_RADIUS)
    painter.setBrush(QColor(COLOR_DIAL))
    painter.drawPath(dial)
    if face is not None:
        side = int(DIAL_RADIUS * 2)
        portrait = face.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        painter.save()
        painter.setClipPath(dial)
        painter.drawImage(QPointF(CENTER.x() - DIAL_RADIUS, CENTER.y() - DIAL_RADIUS), portrait)
        painter.restore()

    _hand(painter=painter, angle_turns=((hour % 12) + minute / 60) / 12, length=HOUR_HAND)
    _hand(painter=painter, angle_turns=minute / 60, length=MINUTE_HAND)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(COLOR_HAND_EDGE))
    painter.drawRect(QRectF(CENTER.x() - 2, CENTER.y() - 2, 4.0, 4.0))
    painter.setBrush(QColor(COLOR_BELL))
    painter.drawRect(QRectF(CENTER.x() - 1, CENTER.y() - 1, 2.0, 2.0))
    painter.end()

    # Nearest-neighbour on the way up keeps every cell a hard-edged square.
    return small.scaled(ICON_SIZE, ICON_SIZE, Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.FastTransformation)


def _to_nsimage(*, image: QImage) -> NSImage:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("could not encode the Dock icon as PNG")
    png = bytes(buffer.data())
    ns_image = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(png, len(png)))
    if ns_image is None:
        raise RuntimeError("AppKit could not read the Dock icon image")
    return ns_image


class DockIcon(QObject):
    """Keeps the Dock icon drawn: redraws when the minute or the face changes."""

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._face_path: Optional[Path] = None
        self._face: Optional[QImage] = None
        self._shown: Optional[tuple[Optional[Path], int, int]] = None
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_SECONDS * 1000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def set_face(self, path: Optional[Path]) -> None:
        """Put this portrait in the dial (None for a plain one)."""
        image: Optional[QImage] = None
        if path is not None:
            image = QImage(str(path))
            if image.isNull():
                print(f"ERROR: could not read portrait {path} for the Dock icon")
                image = None
        self._face_path, self._face = path, image
        self.refresh()

    def refresh(self) -> None:
        now = datetime.now()
        wanted = (self._face_path, now.hour, now.minute)
        if wanted == self._shown:
            return
        icon = render_icon(face=self._face, hour=now.hour, minute=now.minute)
        NSApplication.sharedApplication().setApplicationIconImage_(_to_nsimage(image=icon))
        self._shown = wanted
