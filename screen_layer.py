"""A see-through window over one screen that is only ever looked at.

The glow (glow.py) and the completion confetti (celebration.py) both draw over
the whole screen, and both must be impossible to interact with: every click
goes through to whatever is underneath, and showing one never takes focus from
the app being worked in. That lives here, once.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QScreen
from PyQt6.QtWidgets import QWidget


class ScreenLayer(QWidget):
    """A frameless, translucent, click-through window covering ``screen``."""

    def __init__(self, *, screen: QScreen):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool |
            Qt.WindowType.NoDropShadowWindowHint |
            Qt.WindowType.WindowDoesNotAcceptFocus |
            # The one that matters: without it a full-screen window eats clicks.
            Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setGeometry(screen.geometry())
