"""The overlay's chill footer: a small pixelated you, with something to say.

A timer in the corner of the screen quietly argues that the number is the point.
This is the counter-argument, delivered by the one person whose opinion of your
hours you actually can't escape. Every so often it swaps in a different portrait
and a different line; when a task passes its estimate it says something about
that instead. Clicking it asks for another.

The portraits come from ``config.CHILL_FACES_DIR`` (see
scripts/make_chill_faces.py) and are pixelated here, at draw time.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QImage, QMouseEvent, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from config import (
    CHILL_FACE_DISPLAY, CHILL_FACE_GRID, CHILL_ROTATE_MINUTES, COLOR_CARD_BG,
    COLOR_CARD_BORDER, COLOR_CHILL_TEXT, COLOR_WINDOW_BORDER, FONT_FAMILY_SERIF,
)

# Said any time.
LINES: tuple[str, ...] = (
    "hey. be kind of chill.",
    "the hours are a proxy. you know what happens to proxies.",
    "Goodhart says hi.",
    "you'd flag this behavior in a model.",
    "reward hacking your own timesheet is still reward hacking.",
    "nobody cites the timesheet.",
    "you are not the loss function.",
    "it takes the time it takes.",
    "I'm you at lower resolution. I'm fine. you're fine.",
    "the weekly total is not a leaderboard.",
    "a walk counts. not in here, but it counts.",
    "drink some water, optimizer.",
    "you don't have to earn the evening.",
    "one good idea beats six logged hours.",
    "nothing in this window is graded.",
    "this measures time. that's all it measures.",
    "looking at this window is not work, by the way.",
    "exploration has no ETA.",
    "lower the resolution on the worrying too.",
    "more hours is the easy metric, not the right one.",
    "is this the important thing, or the loggable thing?",
    "you can stop optimizing the optimizer now.",
    "future you reads the work, not the log.",
    "slow is fine. confused is fine. both at once is research.",
    # Dylan
    "how many hours must a man log? wrong question.",
    "you don't need a timesheet to know which way the wind blows.",
    "Dylan went electric and got booed. you can take a break.",
    # rationality / EA
    "your timesheet: tractable, neglected, not important.",
    "the marginal logged hour is not cost-effective.",
    "shut up and multiply. just not hours by self-worth.",
    "tsuyoku naritai. but, like, gently.",
    "noticing you're confused is the work. logging it isn't.",
    "expected value of checking this window again: about zero.",
    # fashion
    "nobody asks a good coat how many hours it took.",
    "fit over hours. in trousers and in research.",
    # the day job, and the rest of the website
    "you red-team monitors for a living. go easy on this one.",
    "implementation matters in timesheet evaluations.",
    "this window leaks your access pattern. be more oblivious.",
    "none of those Wikipedia bios list weekly hours.",
    "good beans take hours and nobody times them.",
)

# Said when a task has just passed its estimate.
OVERTIME_LINES: tuple[str, ...] = (
    "past the estimate. the estimate was a guess.",
    "over time. nobody is mad.",
    "the guess was wrong, not you.",
    "it's taking longer. that's information, not a verdict.",
    "estimates are priors. update and carry on.",
    "still going? good. or stop. also good.",
    "off by a constant factor. classic.",
    "planning fallacy. take the outside view, then carry on.",
    "it was a point estimate. you were owed a distribution.",
    "how does it feel, to be over the estimate? fine, actually.",
    "the times are a-changin'. the estimate was always going to.",
    "ran long? so do most trousers. that's what hems are for.",
)


def pixelate(image: QImage, *, grid: int, display: int, device_pixel_ratio: float) -> QPixmap:
    """``image`` as a ``display``-point square made of ``grid`` x ``grid`` hard-edged blocks."""
    small = image.scaled(grid, grid, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    side = round(display * device_pixel_ratio)
    # Nearest-neighbour on the way back up is what keeps the blocks crisp.
    big = small.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.FastTransformation)
    pixmap = QPixmap.fromImage(big)
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    return pixmap


class ChillBuddy(QWidget):
    """Portrait on the left, its current line in a small card on the right."""

    # The portrait now showing (a Path), for the Dock icon to wear the same face.
    face_changed = pyqtSignal(object)

    def __init__(self, faces_dir: Path, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._faces: list[Path] = sorted(faces_dir.glob("*.png")) if faces_dir.is_dir() else []
        self._face: Optional[Path] = None
        self._line: str = ""
        self._rng = random.Random()

        layout = QHBoxLayout()
        layout.setContentsMargins(4, 4, 4, 2)
        layout.setSpacing(8)

        self.face_label = QLabel()
        self.face_label.setFixedSize(CHILL_FACE_DISPLAY + 4, CHILL_FACE_DISPLAY + 4)
        self.face_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.face_label.setStyleSheet(
            f"border: 2px solid {COLOR_WINDOW_BORDER}; background: {COLOR_CARD_BG};")
        layout.addWidget(self.face_label)

        self.line_label = QLabel()
        font = QFont(FONT_FAMILY_SERIF, 13)
        font.setStyleHint(QFont.StyleHint.Serif)
        font.setItalic(True)
        self.line_label.setFont(font)
        self.line_label.setWordWrap(True)
        self.line_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.line_label.setMinimumWidth(150)
        # Ignored vertically: a wrapped label otherwise asks for a height that
        # depends on a width it doesn't have yet, and the overlay jitters as
        # the lines change. The portrait sets the row's height instead.
        self.line_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.line_label.setStyleSheet(f"""
            color: {COLOR_CHILL_TEXT};
            background-color: {COLOR_CARD_BG};
            border: 1px solid {COLOR_CARD_BORDER};
            border-radius: 8px;
            padding: 4px 10px;
        """)
        layout.addWidget(self.line_label, stretch=1)

        self.setLayout(layout)
        self.setFixedHeight(CHILL_FACE_DISPLAY + 4 + 6)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("click for another")

        if not self._faces:
            # Loud, because a missing portrait folder shouldn't pass for a design
            # choice -- but the lines still stand on their own without a face.
            print(f"WARNING: no portraits in {faces_dir} -- the chill footer will show "
                  f"its lines without a face. Make some with: "
                  f".venv/bin/python scripts/make_chill_faces.py --from <photo folder> --apply")
            self.face_label.hide()

        self._timer = QTimer(self)
        self._timer.setInterval(CHILL_ROTATE_MINUTES * 60 * 1000)
        self._timer.timeout.connect(self.next)
        self._timer.start()
        self.next()

    @property
    def line(self) -> str:
        return self._line

    @property
    def face(self) -> Optional[Path]:
        return self._face

    def next(self) -> None:
        """A different face and a different any-time line."""
        self._show(lines=LINES)

    def say_overtime(self) -> None:
        """A line for the moment a task passes its estimate."""
        self._show(lines=OVERTIME_LINES)

    def _show(self, *, lines: tuple[str, ...]) -> None:
        self._line = self._pick(options=lines, current=self._line)
        self.line_label.setText(self._line)
        if self._faces:
            self._face = self._pick(options=tuple(self._faces), current=self._face)
            image = QImage(str(self._face))
            if image.isNull():
                print(f"ERROR: could not read portrait {self._face}")
            else:
                self.face_label.setPixmap(pixelate(
                    image, grid=CHILL_FACE_GRID, display=CHILL_FACE_DISPLAY,
                    device_pixel_ratio=self.devicePixelRatioF()))
                self.face_changed.emit(self._face)
        # Whatever is showing gets its full stretch before the next change.
        self._timer.start()

    def _pick(self, *, options: tuple, current):
        """A random option, never the one already showing when there's a choice."""
        choices = [o for o in options if o != current] or list(options)
        return self._rng.choice(choices)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.next()
        event.accept()
