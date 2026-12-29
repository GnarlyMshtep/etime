"""See and hear what happens when a task reaches its estimate, without waiting for one.

A random bird starts singing and the screen edges glow, exactly as in the app.
In the app the birdsong loops until you acknowledge it; here it stops by itself
after a few seconds (or pass how many: ``preview_chime.py 40`` for a whole loop).

    .venv/bin/python scripts/preview_chime.py

To hear one particular clip: ``afplay assets/birds/robin.m4a``.

``preview_chime.py --ambitious`` shows the other one instead: the silent green
glow for a task passing its ambitious time.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import COLOR_GLOW_AMBITIOUS, GLOW_DURATION_MS, GLOW_ENABLED  # noqa: E402
from glow import ScreenGlow  # noqa: E402
from sounds import start_birdsong, stop_alarm  # noqa: E402

DEFAULT_SECONDS = 12


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("seconds", nargs="?", type=int, default=DEFAULT_SECONDS,
                        help="how long the bird sings")
    parser.add_argument("--ambitious", action="store_true",
                        help="the silent green glow for passing the ambitious time")
    args = parser.parse_args()
    seconds: int = args.seconds
    app = QApplication(sys.argv[:1])
    if args.ambitious:
        if not GLOW_ENABLED:
            sys.exit("Glow is off (GLOW_ENABLED = False in config.py), so there is nothing to show")
        print("Green glow, no sound")
        green = ScreenGlow()
        green.pulse(color=COLOR_GLOW_AMBITIOUS)
        QTimer.singleShot(GLOW_DURATION_MS + 300, app.quit)
        app.exec()
        return
    singer = start_birdsong()
    print(f"Singing for {seconds}s: {singer or 'no bird (custom chime, or no clips -- see above)'}")
    glow = ScreenGlow()
    if GLOW_ENABLED:
        glow.pulse()
    else:
        print("Glow is off (GLOW_ENABLED = False in config.py)")

    def finish() -> None:
        stop_alarm()
        app.quit()

    QTimer.singleShot(seconds * 1000, finish)
    app.exec()


if __name__ == "__main__":
    main()
