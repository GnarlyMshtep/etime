"""Data models for etime application."""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, List
import uuid


class TaskState(str, Enum):
    """Task lifecycle states."""
    BACKLOG = "backlog"    # Created but not started (rare, since we auto-start)
    ONGOING = "ongoing"    # Timer running
    PAUSED = "paused"      # Timer stopped, can resume
    COMPLETED = "completed"


@dataclass
class Task:
    """Represents a single time-tracked task."""

    id: str                              # uuid4 string
    name: str                            # e.g., "implement baseline"
    estimated_seconds: int               # e.g., 1800 for 30 min; 0 = no estimate (open-ended)
    state: TaskState = TaskState.ONGOING
    elapsed_seconds: float = 0.0         # Accumulated time
    created_at: str = ""                 # ISO format timestamp
    started_at: Optional[str] = None     # When first started
    completed_at: Optional[str] = None   # When completed
    ambitious_seconds: Optional[int] = None  # Stretch goal time (must be <= estimated)
    linear_issue: Optional[str] = None   # e.g., "MSH-28" (for future use)
    last_alarm_level: int = 0            # 0=none, 1=overtime, 2=2x, 3=3x...
    work_intervals: List[dict] = field(default_factory=list)  # [{"start": ISO, "end": ISO|None}]
    parent_task_id: Optional[str] = None  # ID of parent task (for subtasks)
    is_stashed: bool = False  # Hidden from default view but not completed
    is_collapsed: bool = False  # When True, this task's subtree is folded (hidden) in the overlay
    # ISO timestamp of when this task started waiting on something external (a
    # reply, a sweep, a build). Deliberately a field on a paused task rather than
    # a new TaskState: waiting is about *why* it's parked, and everything that
    # reasons about state — the dashboard, the review, the alarms — should go on
    # treating it as plain paused.
    waiting_since: Optional[str] = None
    # True when the task was written into the log after the fact by a script
    # (scripts/log_past_block.py), rather than entered through the app.
    backfilled: bool = False
    # Ids of further tasks this one also counts under, besides its tree parent --
    # a metagrad meeting is filed under "meetings" but is metagrad work too. Only
    # the dashboard reads it (each id is resolved to its root tag there); the
    # overlay tree, moves, and folding go by parent_task_id alone.
    also_under: List[str] = field(default_factory=list)

    def __post_init__(self):
        """Auto-generate ID and timestamp if not provided."""
        if not self.id:
            self.id = str(uuid.uuid4())
        if not self.created_at:
            self.created_at = datetime.now().isoformat()

    @property
    def has_estimate(self) -> bool:
        """False for an open-ended task: one created with no estimate.

        Such a task only counts up. Its time is compared to nothing, so it never
        goes overtime, never chimes, and stays out of the dashboard's
        estimate-vs-actual figures. There is deliberately no separate flag for
        this -- leaving the estimate off is the whole gesture.
        """
        return self.estimated_seconds > 0

    @property
    def is_overtime(self) -> bool:
        """Past its estimate. Never true of a task that has none."""
        return self.has_estimate and self.elapsed_seconds >= self.estimated_seconds

    def overtime_level(self) -> int:
        """How many whole estimates have gone by: 0 under the estimate, 1 past it, 2 past double...

        The level ``last_alarm_level`` is compared against, so everything that
        re-derives that field after changing a task's time or estimate agrees
        with the timer about where the task stands.
        """
        if not self.has_estimate:
            return 0
        return int(self.elapsed_seconds / self.estimated_seconds)

    def to_dict(self) -> dict:
        """Convert Task to dictionary for JSON serialization."""
        d = asdict(self)
        d['state'] = self.state.value
        return d

    def start_interval(self) -> None:
        """Record the start of a new work interval (task started/resumed).

        A task that is already running keeps the interval it has. Starting one
        twice used to append a second open interval, and since compute_elapsed
        treats every open interval as ending *now*, the task then counted at
        double speed -- and the extra interval was never closed again, because
        end_interval only ever looked at the last one.
        """
        if any(iv.get("end") is None for iv in self.work_intervals):
            return
        self.work_intervals.append({"start": datetime.now().isoformat(), "end": None})

    def end_interval(self) -> None:
        """Close every open work interval (task paused/completed).

        Every one, not just the last: a task already carrying a stale open
        interval heals the next time it is paused, instead of counting double
        for as long as it exists.
        """
        now = datetime.now().isoformat()
        for iv in self.work_intervals:
            if iv.get("end") is None:
                iv["end"] = now

    @staticmethod
    def _interval_end(iv: dict, now: datetime) -> datetime:
        """End of an interval, treating an open (running) interval as ending now."""
        return datetime.fromisoformat(iv["end"]) if iv["end"] else now

    def add_manual_minutes(self, minutes: int) -> dict:
        """Backfill ``minutes`` of work ending now, attributed to [now - minutes, now].

        Adds a closed work interval covering the last ``minutes`` minutes (this
        feeds the dashboard's time-of-day view, so the time lands in the window
        just before now) and bumps ``elapsed_seconds`` by exactly ``minutes``.

        We add to the *prior* elapsed rather than re-derive purely from intervals:
        a legacy task with no ``work_intervals`` carries its time in
        ``elapsed_seconds`` (compute_elapsed's fallback), which adding an interval
        would otherwise shadow away.

        The interval is inserted *before* any trailing open interval, never after,
        so the "open interval is always last" invariant that start_interval /
        end_interval rely on is preserved. Returns the added interval dict.
        """
        now = datetime.now()
        start = now - timedelta(minutes=minutes)
        interval = {"start": start.isoformat(), "end": now.isoformat()}
        prior = self.compute_elapsed()
        if self.work_intervals and self.work_intervals[-1]["end"] is None:
            # Keep the running (open) interval last.
            self.work_intervals.insert(len(self.work_intervals) - 1, interval)
        else:
            self.work_intervals.append(interval)
        self.elapsed_seconds = prior + minutes * 60
        return interval

    def subtract_manual_minutes(self, minutes: int) -> float:
        """Remove up to ``minutes`` from the newest end of the timeline.

        Trims work intervals from the most recent end backwards (so it undoes the
        "latest" time, mirroring add), capped at the time actually spent — elapsed
        never goes below zero. A running (open) interval is clamped forward, never
        deleted, so the task keeps ticking. Returns the seconds actually removed,
        which is less than requested when capped.
        """
        now = datetime.now()
        req = minutes * 60

        if not self.work_intervals:
            # Legacy task: time lives only in elapsed_seconds, nothing to trim.
            removed = min(req, self.elapsed_seconds)
            self.elapsed_seconds = max(0.0, self.elapsed_seconds - removed)
            return removed

        def _dur(iv: dict) -> float:
            start = datetime.fromisoformat(iv["start"])
            return (self._interval_end(iv, now) - start).total_seconds()

        interval_total = sum(_dur(iv) for iv in self.work_intervals)
        budget = min(req, interval_total)
        remaining = budget

        # Process newest-end first. List order isn't chronological (backfills are
        # inserted, not time-ordered), so sort by end descending rather than trust
        # positional order.
        order = sorted(
            range(len(self.work_intervals)),
            key=lambda i: self._interval_end(self.work_intervals[i], now),
            reverse=True,
        )
        to_delete: set[int] = set()
        for i in order:
            if remaining <= 1e-9:
                break
            iv = self.work_intervals[i]
            start = datetime.fromisoformat(iv["start"])
            end = self._interval_end(iv, now)
            dur = (end - start).total_seconds()
            if iv["end"] is None:
                # Open interval — clamp its start forward (never delete) so it
                # stays open and keeps ticking.
                trim = min(remaining, dur)
                iv["start"] = min(now, start + timedelta(seconds=trim)).isoformat()
                remaining -= trim
            elif dur <= remaining + 1e-9:
                to_delete.add(i)
                remaining -= dur
            else:
                # Partial trim from this closed interval's end.
                iv["end"] = (end - timedelta(seconds=remaining)).isoformat()
                remaining = 0.0

        if to_delete:
            self.work_intervals = [
                iv for j, iv in enumerate(self.work_intervals) if j not in to_delete
            ]

        removed = budget - remaining
        self.elapsed_seconds = max(0.0, self.elapsed_seconds - removed)
        return removed

    def compute_elapsed(self) -> float:
        """Compute elapsed seconds from work intervals (single source of truth).

        Falls back to self.elapsed_seconds for old tasks without intervals,
        ensuring full backwards compatibility.
        """
        if not self.work_intervals:
            return self.elapsed_seconds
        total = 0.0
        now = datetime.now()
        for iv in self.work_intervals:
            start = datetime.fromisoformat(iv["start"])
            end = datetime.fromisoformat(iv["end"]) if iv["end"] else now
            total += (end - start).total_seconds()
        return total

    @classmethod
    def from_dict(cls, d: dict) -> 'Task':
        """Create Task from dictionary (JSON deserialization)."""
        d['state'] = TaskState(d['state'])
        # Handle old data missing fields
        if 'ambitious_seconds' not in d:
            d['ambitious_seconds'] = None
        if 'work_intervals' not in d:
            d['work_intervals'] = []
        if 'parent_task_id' not in d:
            d['parent_task_id'] = None
        if 'is_stashed' not in d:
            d['is_stashed'] = False
        if 'is_collapsed' not in d:
            d['is_collapsed'] = False
        if 'waiting_since' not in d:
            d['waiting_since'] = None
        if 'backfilled' not in d:
            d['backfilled'] = False
        if 'also_under' not in d:
            d['also_under'] = []
        return cls(**d)
