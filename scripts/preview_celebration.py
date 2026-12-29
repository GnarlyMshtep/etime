"""See and hear what completing a task does, without completing one.

    .venv/bin/python scripts/preview_celebration.py               # an ordinary finish
    .venv/bin/python scripts/preview_celebration.py --ambitious   # inside the ambitious time
    .venv/bin/python scripts/preview_celebration.py --variant fireworks
    .venv/bin/python scripts/preview_celebration.py --all         # every variant in turn

The confetti starts from the middle of the main screen here; in the app it
starts from the completed task's row. ``--quiet`` leaves the jingle out.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from celebration import VARIANTS, Celebration  # noqa: E402
from sounds import play_ambitious_success_sound, play_success_sound  # noqa: E402

PAUSE_MS = 400       # between one variant and the next, with --all
WAIT_MS = 4600       # longer than the longest celebration


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ambitious", action="store_true", help="the big version")
    parser.add_argument("--variant", choices=sorted(VARIANTS), help="which one (default: random)")
    parser.add_argument("--all", action="store_true", help="every variant, one after another")
    parser.add_argument("--quiet", action="store_true", help="no jingle")
    args = parser.parse_args()

    app = QApplication(sys.argv[:1])
    celebration = Celebration()
    origin = app.primaryScreen().geometry().center()
    queue: list[str | None] = list(VARIANTS) if args.all else [args.variant]

    def play_next() -> None:
        if not queue:
            app.quit()
            return
        if not args.quiet:
            play_ambitious_success_sound() if args.ambitious else play_success_sound()
        shown = celebration.celebrate(origin=origin, strong=args.ambitious, variant=queue.pop(0))
        print(f"Celebration: {shown}{' (the big one)' if args.ambitious else ''}")
        QTimer.singleShot(WAIT_MS + PAUSE_MS, play_next)

    play_next()
    app.exec()


if __name__ == "__main__":
    main()
