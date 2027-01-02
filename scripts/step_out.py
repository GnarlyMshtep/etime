"""Take a stretch out of the running task: "the last 15 minutes were something else".

The running task's open interval is cut in two -- it stops at ``--from`` and
starts again at ``--until`` (default: now) -- so the task keeps running and the
gap is free for the thing that really happened, which log_past_block.py files:

    python scripts/step_out.py --from "4:55pm" --until "5:10pm"     # says what it would do
    ... --apply                                                      # writes it
    python scripts/log_past_block.py --name "quick call" --under brief-communic \\
        --when "today 4:55pm-5:10pm" --state completed --apply

``--task`` picks the task by name when more than one is running. An alarm that
had already gone off is re-armed if the shorter clock is back under the
estimate, the same as removing minutes in the app. etime must be quit while
this writes -- it holds the task list in memory -- and started again afterwards.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import ACTIVE_FILE  # noqa: E402
from log_past_block import assert_etime_not_running, backup  # noqa: E402
from models import Task, TaskState  # noqa: E402
from storage import load_active_tasks, save_active_tasks  # noqa: E402
from time_range import _parse_clock  # noqa: E402


def parse_clock(*, text: str, flag: str) -> datetime:
    """'4:55pm' or '16:55', today."""
    try:
        return _parse_clock(text.strip(), on=date.today())
    except ValueError as exc:
        sys.exit(f"{flag} {text!r}: {exc}")


def find_running(tasks: list[Task], *, needle: Optional[str]) -> Task:
    running = [t for t in tasks if t.state == TaskState.ONGOING]
    if needle:
        running = [t for t in running if needle.lower() in t.name.lower()]
    if len(running) != 1:
        names = ", ".join(repr(t.name) for t in running) or "none"
        sys.exit(f"need exactly one running task to step out of, found: {names} (use --task)")
    return running[0]


def split_open_interval(*, task: Task, left: datetime, back: datetime) -> list[dict]:
    """The task's intervals with the open one ended at ``left`` and reopened at ``back``."""
    open_at = [i for i, iv in enumerate(task.work_intervals) if iv["end"] is None]
    if len(open_at) != 1:
        sys.exit(f"{task.name!r} has {len(open_at)} open intervals, expected 1")
    index = open_at[0]
    start = datetime.fromisoformat(task.work_intervals[index]["start"])
    if left <= start:
        sys.exit(f"--from {left:%H:%M} is not after the task's current start, {start:%H:%M:%S}")
    return (task.work_intervals[:index]
            + [{"start": start.isoformat(), "end": left.isoformat()},
               {"start": back.isoformat(), "end": None}]
            + task.work_intervals[index + 1:])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="left", required=True, help='when you left the task, e.g. "4:55pm"')
    ap.add_argument("--until", dest="back", default=None, help="when you came back to it (default: now)")
    ap.add_argument("--task", default=None, help="name or substring, when more than one task is running")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    now = datetime.now()
    left = parse_clock(text=args.left, flag="--from")
    back = parse_clock(text=args.back, flag="--until") if args.back else now
    if not left < back <= now:
        sys.exit(f"need --from < --until <= now, got {left:%H:%M} / {back:%H:%M} / {now:%H:%M}")

    tasks = load_active_tasks()
    task = find_running(tasks, needle=args.task)
    before = task.compute_elapsed()
    was_level = task.last_alarm_level
    task.work_intervals = split_open_interval(task=task, left=left, back=back)
    task.elapsed_seconds = task.compute_elapsed()
    if task.has_estimate:
        task.last_alarm_level = min(was_level, task.overtime_level())

    print(f"{task.name!r}: take out {left:%H:%M} - {back:%H:%M} "
          f"({(back - left).total_seconds() / 60:.0f} min), running again since {back:%H:%M}")
    print(f"  clock {before / 60:.1f} -> {task.elapsed_seconds / 60:.1f} min")
    if task.last_alarm_level != was_level:
        print(f"  alarm re-armed (level {was_level} -> {task.last_alarm_level}): "
              f"it is back under its {task.estimated_seconds / 60:.0f} min estimate")

    if not args.apply:
        print("\n(dry run -- pass --apply to write)")
        return

    assert_etime_not_running()
    dest = backup(ACTIVE_FILE)
    save_active_tasks(tasks)
    print(f"\nBacked up to {dest}")
    print("Written; start etime and the task is running")


if __name__ == "__main__":
    main()
