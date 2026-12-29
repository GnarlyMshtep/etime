"""Pixel confetti over the screen when a task is completed.

Finishing something should feel like something. So a completed task throws a
small handful of chunky pixels from its row in the overlay -- confetti, or
sparkles, or a single firework, or a few falling stars; which one is the luck of
the draw, and never the same twice running. Finishing inside the ambitious time
gets the big version: the whole screen, three times the pixels, and sparkles on
top.

Everything is drawn on a coarse grid (``CELEBRATION_PIXEL`` screen pixels to one
art pixel) with hard edges and no fading: particles tumble through a few frames
and blink out, the way they would on an old console. Like the glow, the layer
lets every click through and never takes focus (screen_layer.py).
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Callable, Optional

from PyQt6.QtCore import QObject, QPoint, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter, QPaintEvent, QScreen

from config import CELEBRATION_PIXEL
from screen_layer import ScreenLayer

FPS = 30
FLICKER_SECONDS = 0.22       # a particle blinks for this long before it goes
SHADOW = QColor(38, 30, 46, 150)  # one art pixel down-right, so pale pixels show on white

# ---------------------------------------------------------------- sprites
# Rows of '#' (drawn) and '.' (not). A particle shows one frame at a time.
Sprite = tuple[str, ...]

BIT: Sprite = ("#",)
CHIP: Sprite = ("##", "##")
BAR_H: Sprite = ("###",)
BAR_V: Sprite = ("#", "#", "#")
PLUS: Sprite = (".#.", "###", ".#.")
GLINT: Sprite = ("..#..", "..#..", "#####", "..#..", "..#..")
FLARE: Sprite = (
    "...#...",
    "...#...",
    "..###..",
    "#######",
    "..###..",
    "...#...",
    "...#...",
)
STAR: Sprite = (
    "...#...",
    "..###..",
    "#######",
    ".#####.",
    "..###..",
    ".##.##.",
    ".#...#.",
)
HEART: Sprite = (
    ".##.##.",
    "#######",
    "#######",
    ".#####.",
    "..###..",
    "...#...",
)

TUMBLE: tuple[Sprite, ...] = (BAR_H, CHIP, BAR_V, CHIP)       # a scrap of paper turning over
TWINKLE: tuple[Sprite, ...] = (BIT, PLUS, GLINT, FLARE, GLINT, PLUS, BIT)
EMBER: tuple[Sprite, ...] = (CHIP, CHIP, CHIP, BIT)           # a firework spark burning down

PARTY = ("#FF5D73", "#FFC857", "#5BC0EB", "#9BE564", "#C792EA", "#FF9F1C")
SHINE = ("#FFC533", "#FFDD6B", "#6CCBF2", "#FFFFFF")  # mostly gold: white alone is lost on a pale screen
WHITE = "#FFFFFF"


@dataclass
class Particle:
    """One sprite in flight. Positions are in art pixels, times in seconds."""
    x: float
    y: float
    vx: float
    vy: float
    gravity: float
    drag: float               # share of speed lost per second
    born: float               # seconds after the celebration starts
    life: float
    color: QColor
    frames: tuple[Sprite, ...]
    loops: bool               # True: cycle the frames; False: play them once over the life
    frame_seconds: float = 0.09
    phase: int = 0            # which frame a looping particle starts on

    def advance(self, *, dt: float) -> None:
        self.vy += self.gravity * dt
        damp = max(0.0, 1.0 - self.drag * dt)
        self.vx *= damp
        self.vy *= damp
        self.x += self.vx * dt
        self.y += self.vy * dt

    def sprite(self, *, age: float) -> Sprite:
        if self.loops:
            return self.frames[(self.phase + int(age / self.frame_seconds)) % len(self.frames)]
        return self.frames[min(len(self.frames) - 1, int(age / self.life * len(self.frames)))]


@dataclass(frozen=True)
class Stage:
    """Where a celebration plays: one screen, measured in art pixels."""
    width: int
    height: int
    origin_x: float           # the completed task's row
    origin_y: float
    strong: bool
    rng: random.Random


# ---------------------------------------------------------------- the variants
def burst(stage: Stage) -> list[Particle]:
    """Confetti thrown out from the task's row in every direction."""
    rng = stage.rng
    particles: list[Particle] = []
    for _ in range(120 if stage.strong else 36):
        angle = rng.uniform(0.0, 2.0 * math.pi)
        speed = rng.uniform(30.0, 175.0 if stage.strong else 115.0)
        particles.append(Particle(
            x=stage.origin_x, y=stage.origin_y,
            vx=math.cos(angle) * speed, vy=math.sin(angle) * speed - 40.0,
            gravity=150.0, drag=1.2,
            born=rng.uniform(0.0, 0.08),
            life=rng.uniform(1.3, 2.2) if stage.strong else rng.uniform(0.9, 1.5),
            color=QColor(rng.choice(PARTY)), frames=TUMBLE, loops=True,
            phase=rng.randrange(len(TUMBLE)),
        ))
    return particles


def poppers(stage: Stage) -> list[Particle]:
    """Party poppers from the bottom corners -- just the nearer one for an ordinary finish."""
    rng = stage.rng
    left, right = (0.0, 1.0), (float(stage.width), -1.0)  # (corner x, which way is inward)
    if stage.strong:
        corners = [left, right]
    else:
        corners = [left if stage.origin_x < stage.width / 2 else right]
    particles: list[Particle] = []
    for corner_x, inward in corners:
        for _ in range(80 if stage.strong else 30):
            angle = math.radians(rng.uniform(35.0, 80.0))  # above the horizontal
            speed = rng.uniform(110.0, 250.0) * (1.0 if stage.strong else 0.8)
            particles.append(Particle(
                x=corner_x, y=float(stage.height),
                vx=inward * math.cos(angle) * speed, vy=-math.sin(angle) * speed,
                gravity=190.0, drag=0.6,
                born=rng.uniform(0.0, 0.15),
                life=rng.uniform(1.6, 2.4),
                color=QColor(rng.choice(PARTY)), frames=TUMBLE, loops=True,
                phase=rng.randrange(len(TUMBLE)),
            ))
    return particles


def sparkles(stage: Stage) -> list[Particle]:
    """Twinkles that open and close: around the task's row, or all over the screen."""
    rng = stage.rng
    particles: list[Particle] = []
    for _ in range(70 if stage.strong else 26):
        if stage.strong:
            x, y = rng.uniform(4.0, stage.width - 4.0), rng.uniform(4.0, stage.height - 4.0)
        else:
            angle, reach = rng.uniform(0.0, 2.0 * math.pi), 55.0 * math.sqrt(rng.random())
            x = min(max(stage.origin_x + math.cos(angle) * reach, 4.0), stage.width - 4.0)
            y = min(max(stage.origin_y + math.sin(angle) * reach, 4.0), stage.height - 4.0)
        particles.append(Particle(
            x=x, y=y, vx=0.0, vy=0.0, gravity=0.0, drag=0.0,
            born=rng.uniform(0.0, 2.2 if stage.strong else 0.9),
            life=rng.uniform(0.45, 0.65),
            color=QColor(rng.choice(SHINE)), frames=TWINKLE, loops=False,
        ))
    return particles


def fireworks(stage: Stage) -> list[Particle]:
    """Rockets that climb from the bottom edge and burst: one, or five across the screen."""
    rng = stage.rng
    particles: list[Particle] = []
    shells = 5 if stage.strong else 1
    for shell in range(shells):
        if stage.strong:
            lane = stage.width / shells
            x = lane * shell + rng.uniform(0.2, 0.8) * lane
        else:
            x = min(max(stage.origin_x + rng.uniform(-50.0, 50.0), 20.0), stage.width - 20.0)
        launch = shell * 0.35 + rng.uniform(0.0, 0.15)
        rise = rng.uniform(0.5, 0.65)
        top = stage.height * rng.uniform(0.15, 0.45)
        speed = (stage.height - top) / rise
        particles.append(Particle(  # the rocket
            x=x, y=float(stage.height), vx=0.0, vy=-speed, gravity=0.0, drag=0.0,
            born=launch, life=rise, color=QColor(WHITE), frames=(BAR_V,), loops=True,
        ))
        for step in range(1, 6):  # sparks left hanging behind it
            share = step / 6
            particles.append(Particle(
                x=x, y=stage.height - (stage.height - top) * share, vx=0.0, vy=6.0,
                gravity=0.0, drag=0.0, born=launch + rise * share, life=0.3,
                color=QColor(SHINE[0]), frames=(BIT,), loops=True,
            ))
        color = rng.choice(PARTY)
        sparks = 40 if stage.strong else 28
        for ring, ring_speed in ((sparks, 1.0), (sparks // 2, 0.5)):
            for index in range(ring):
                angle = 2.0 * math.pi * (index + rng.uniform(-0.3, 0.3)) / ring
                velocity = rng.uniform(70.0, 95.0) * ring_speed
                particles.append(Particle(
                    x=x, y=top, vx=math.cos(angle) * velocity, vy=math.sin(angle) * velocity,
                    gravity=55.0, drag=1.6,
                    born=launch + rise, life=rng.uniform(0.8, 1.2),
                    color=QColor(color if rng.random() < 0.8 else WHITE),
                    frames=EMBER, loops=False,
                ))
    return particles


def star_fall(stage: Stage) -> list[Particle]:
    """Stars and hearts drifting down: above the task's row, or across the whole screen."""
    rng = stage.rng
    particles: list[Particle] = []
    for _ in range(60 if stage.strong else 18):
        if stage.strong:
            x = rng.uniform(4.0, stage.width - 4.0)
        else:
            x = min(max(stage.origin_x + rng.uniform(-70.0, 70.0), 4.0), stage.width - 4.0)
        shape = rng.choice((STAR, STAR, HEART))
        particles.append(Particle(
            x=x, y=-6.0, vx=rng.uniform(-12.0, 12.0), vy=rng.uniform(70.0, 130.0),
            gravity=0.0, drag=0.0,
            born=rng.uniform(0.0, 1.6 if stage.strong else 0.7),
            life=rng.uniform(2.0, 3.0) if stage.strong else rng.uniform(1.2, 1.8),
            color=QColor(rng.choice(PARTY[:2] if shape is HEART else SHINE[:3] + PARTY[3:5])),
            frames=(shape,), loops=True,
        ))
    return particles


Variant = Callable[[Stage], list[Particle]]
VARIANTS: dict[str, Variant] = {
    "confetti burst": burst,
    "party poppers": poppers,
    "sparkles": sparkles,
    "fireworks": fireworks,
    "falling stars": star_fall,
}


def compose(*, name: str, stage: Stage) -> list[Particle]:
    """The particles for one celebration. A strong one adds sparkles over the top
    (or, when it is the sparkles, a burst underneath)."""
    particles = VARIANTS[name](stage)
    if stage.strong:
        particles += burst(stage) if name == "sparkles" else sparkles(stage)
    return particles


# ---------------------------------------------------------------- drawing
class CelebrationLayer(ScreenLayer):
    """One celebration on one screen. Emits ``finished`` when the last pixel is gone."""

    finished = pyqtSignal()

    def __init__(self, *, screen: QScreen, particles: list[Particle]):
        super().__init__(screen=screen)
        self._particles = particles
        self._seconds = 0.0
        self._frame = 0
        self._ends = max(p.born + p.life for p in particles)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(round(1000 / FPS))
        self._timer.timeout.connect(self.step)

    @property
    def seconds_long(self) -> float:
        return self._ends

    def start(self) -> None:
        self.show()
        self._timer.start()

    def step(self) -> None:
        """Move everything on by one frame."""
        dt = 1.0 / FPS
        self._seconds += dt
        self._frame += 1
        for particle in self._particles:
            if particle.born <= self._seconds < particle.born + particle.life:
                particle.advance(dt=dt)
        if self._seconds >= self._ends:
            self._timer.stop()
            self.finished.emit()
            return
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)  # no antialiasing, on purpose
        size = CELEBRATION_PIXEL
        for particle in self._particles:
            age = self._seconds - particle.born
            if age < 0.0 or age >= particle.life:
                continue
            if particle.life - age < FLICKER_SECONDS and self._frame % 2:
                continue
            sprite = particle.sprite(age=age)
            left = round(particle.x - len(sprite[0]) / 2)
            top = round(particle.y - len(sprite) / 2)
            cells = [(left + column, top + row)
                     for row, line in enumerate(sprite)
                     for column, mark in enumerate(line) if mark == "#"]
            for cell_x, cell_y in cells:
                painter.fillRect((cell_x + 1) * size, (cell_y + 1) * size, size, size, SHADOW)
            for cell_x, cell_y in cells:
                painter.fillRect(cell_x * size, cell_y * size, size, size, particle.color)
        painter.end()


class Celebration(QObject):
    """Throws a celebration at a point on screen. ``celebrate()`` cleans up after itself."""

    def __init__(self, parent: Optional[QObject] = None, *, seed: Optional[int] = None):
        super().__init__(parent)
        self._rng = random.Random(seed)
        self._last: Optional[str] = None
        self._layers: list[CelebrationLayer] = []

    @property
    def running(self) -> int:
        return len(self._layers)

    def build(self, *, screen: QScreen, origin: QPoint, strong: bool,
              variant: Optional[str] = None) -> tuple[str, CelebrationLayer]:
        """A layer ready to start, and the name of what it will show.

        ``variant`` picks one by name; left out, it is any but the last one shown.
        """
        if variant is None:
            variant = self._rng.choice([name for name in VARIANTS if name != self._last])
        elif variant not in VARIANTS:
            raise ValueError(f"no celebration called {variant!r}; there are {sorted(VARIANTS)}")
        self._last = variant
        area = screen.geometry()
        stage = Stage(
            width=area.width() // CELEBRATION_PIXEL,
            height=area.height() // CELEBRATION_PIXEL,
            origin_x=(origin.x() - area.x()) / CELEBRATION_PIXEL,
            origin_y=(origin.y() - area.y()) / CELEBRATION_PIXEL,
            strong=strong, rng=self._rng,
        )
        return variant, CelebrationLayer(screen=screen, particles=compose(name=variant, stage=stage))

    def celebrate(self, *, origin: QPoint, strong: bool, variant: Optional[str] = None) -> str:
        """Play one on the screen that holds ``origin`` (global coordinates). Returns its name."""
        screen = QGuiApplication.screenAt(origin)
        if screen is None:
            raise ValueError(f"no screen at {origin.x()},{origin.y()} to celebrate on")
        name, layer = self.build(screen=screen, origin=origin, strong=strong, variant=variant)
        self._layers.append(layer)
        layer.finished.connect(lambda: self._clear(layer=layer))
        layer.start()
        return name

    def _clear(self, *, layer: CelebrationLayer) -> None:
        if layer in self._layers:
            self._layers.remove(layer)
        layer.close()
        layer.deleteLater()
