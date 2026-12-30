"""Start a task that is already under way: "started 5 minutes ago, still going".

log_past_block.py files a stretch that is over. This is for the one that isn't:
the task goes into the overlay *running*, with its clock already showing the
time since ``--started``. Leave ``--started`` off for "starting now".

    python scripts/start_task.py --name "write to Gaurav" --under "eval awareness" \\
        --started "9:07pm" --minutes 15            # says what it would do
    ... --apply                                     # writes it

``--minutes 0`` (or leaving it off) makes it open-ended. etime must be quit
while this writes -- it holds the task list in memory -- and started again
afterwards; the task is running from the moment it loads.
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
from log_past_block import assert_etime_not_running, backup, find_parent, subtree_end  # noqa: E402
from models import Task, TaskState  # noqa: E402
from storage import load_active_tasks, save_active_tasks  # noqa: E402
from time_range import _parse_clock  # noqa: E402


def parse_started(*, text: Optional[str], now: datetime) -> datetime:
    """'9:07pm' or '21:07' today. None means now."""
    if not text:
        return now
    try:
        started = _parse_clock(text.strip(), on=date.today())
    except ValueError as exc:
        sys.exit(f"--started {text!r}: {exc}")
    if started > now:
        sys.exit(f"--started {started:%H:%M} is in the future (it is {now:%H:%M}); "
                 f"write am/pm or a 24-hour time")
    return started


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--name", required=True, help="name for the new task")
    ap.add_argument("--under", "--category", dest="under", required=True,
                    help="existing open task to file it under, by name")
    ap.add_argument("--started", default=None, help='when it began today, e.g. "9:07pm" (default: now)')
    ap.add_argument("--minutes", type=int, default=0, help="estimate in minutes (default 0: open-ended)")
    ap.add_argument("--ambitious", type=int, default=0, help="ambitious time in minutes (default: none)")
    ap.add_argument("--also-under", action="append", default=[],
                    help="a further category it counts under; repeatable")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.ambitious and not 0 < args.ambitious <= args.minutes:
        sys.exit("--ambitious must be between 1 and --minutes")

    now = datetime.now()
    started = parse_started(text=args.started, now=now)
    tasks = load_active_tasks()
    parent = find_parent(tasks, name=args.under)
    also = [find_parent(tasks, name=name) for name in args.also_under]
    running = [t.name for t in tasks if t.state == TaskState.ONGOING]

    task = Task(
        id="",
        name=args.name,
        estimated_seconds=args.minutes * 60,
        state=TaskState.ONGOING,
        elapsed_seconds=(now - started).total_seconds(),
        created_at=started.isoformat(),
        started_at=started.isoformat(),
        ambitious_seconds=args.ambitious * 60 if args.ambitious else None,
        work_intervals=[{"start": started.isoformat(), "end": None}],
        parent_task_id=parent.id,
        also_under=[t.id for t in also],
    )

    estimate = f"{args.minutes} min estimate" if args.minutes else "open-ended"
    print(f"{task.name!r} under {parent.name!r}, running since {started:%a %H:%M} "
          f"({task.elapsed_seconds / 60:.0f} min ago), {estimate}")
    if args.minutes and task.elapsed_seconds >= task.estimated_seconds:
        print("  already past its estimate: the birds start as soon as etime loads it")
    if running:
        print(f"  also running right now: {', '.join(repr(name) for name in running)}")

    if not args.apply:
        print("\n(dry run -- pass --apply to write)")
        return

    assert_etime_not_running()
    dest = backup(ACTIVE_FILE)
    tasks.insert(subtree_end(tasks, root=parent), task)
    save_active_tasks(tasks)
    print(f"\nBacked up to {dest}")
    print(f"Added {task.name!r} (id {task.id}); start etime and it is running")


if __name__ == "__main__":
    main()
