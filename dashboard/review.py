"""Weekly-review aggregation: what did I work on, for the weekly summary.

Everything here is derived from ``work_intervals`` clipped to the requested
range, not from ``elapsed_seconds`` / ``completed_at``. A task that spans
Mon->Fri therefore contributes to each of those days rather than dumping its
whole elapsed time on its completion day.

Intervals are *unioned*, never summed: a parent task is often running while one
of its own subtasks runs, so summing durations double-counts wall-clock time
(~7% over the last month of real data).

A task can count under more than one tag: its own root, plus the roots of
whatever its ``also_under`` names (inherited by its subtasks). Each tag then has
two totals. *Full* gives every owner all of the shared time -- the honest
answer to "how long went to metagrad". *Split* divides shared time among its
owners, so the tags still add up to the day; percentages and the stacked daily
chart use split. A tag with no shared work has split == full.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, date, time, timedelta
from typing import Optional

from config import CATEGORY_ESTIMATE_SECONDS

Interval = tuple[datetime, datetime]

# Intervals shorter than this are noise (a mis-start, a nav-through) and are
# dropped from the timeline ribbon only — they still count toward totals.
MIN_BLOCK_SECONDS = 90


# --------------------------------------------------------------------------- #
# Types
# --------------------------------------------------------------------------- #

# How tags roll up for the dashboard's group toggles, keyed by lowercased tag
# name -- a tag is identified by what it's called, since that's what gets
# renamed and re-grouped, and ids mean nothing to a reader of this file.
#
# A tag that isn't named here lands in "unsorted", which the dashboard shows as
# its own chip rather than folding it quietly into one of the three. A new
# category should turn up asking where it belongs, not disappear into "other".
TAG_GROUPS: dict[str, str] = {
    "comms": "strict",
    "misc-research": "strict",
    "metagrad / data poisoning": "strict",
    "eval awareness": "strict",
    "tar": "strict",
    "training transparency mechanisms": "strict",

    "meetings": "loose",
    "erudation": "loose",
    "casi": "loose",
    "os": "loose",

    "social": "other",
    "art": "other",
    "brief-communic": "other",
    "health": "other",
    "utils and infra": "other",
}

UNSORTED_GROUP = "unsorted"


def group_of(tag_name: str) -> str:
    """Which toggle group a tag belongs to."""
    return TAG_GROUPS.get(tag_name.strip().lower(), UNSORTED_GROUP)


@dataclass
class TagRow:
    """One high-level tag (= the root of a task tree) over the range."""
    id: str
    name: str
    seconds: float
    task_count: int
    has_children: bool
    top_tasks: list[dict] = field(default_factory=list)
    # Shared time divided among its owners (see module docstring); == seconds
    # when nothing in the tag is shared.
    split_seconds: float = 0.0
    # "strict" / "loose" / "other" / "unsorted" -- see TAG_GROUPS.
    group: str = UNSORTED_GROUP
    # True when the root is a category tag (the 1-minute estimate etime uses to
    # mark one), as opposed to an ordinary top-level task that was never filed
    # under one. Only the first kind belongs in TAG_GROUPS.
    is_category: bool = False


@dataclass
class TaskRow:
    """One task with any tracked time inside the range."""
    id: str
    name: str
    tag: str
    tag_id: str
    seconds: float                  # clipped to the range, overlaps merged
    total_elapsed_seconds: float    # lifetime elapsed, for context
    estimated_seconds: int
    ambitious_seconds: Optional[int]
    accuracy: float                 # clipped seconds / estimate, 0 if no estimate
    overtime: bool
    within_ambitious: bool
    state: str
    is_root: bool
    parent_task_id: Optional[str]
    subtree_seconds: float          # own time + all descendants', overlaps merged
    first_start: str                # ISO, first work in range
    last_end: str                   # ISO, last work in range
    days: list[str]                 # ISO dates touched inside the range
    created_at: str
    completed_at: str
    backfilled: bool = False        # logged after the fact; its estimate is just its length
    also_tag_ids: list[str] = field(default_factory=list)   # tags besides ``tag``
    also_tags: list[str] = field(default_factory=list)


@dataclass
class Block:
    """A drawable chunk of work on one calendar day.

    A block is *derived*: intervals are clipped to the range, merged, then split
    at midnight, so it does not always correspond to one stored interval. The
    provenance fields say whether this one does — that is the only case the
    dashboard is allowed to drag or stretch, because it is the only case where
    the edit maps back to a single record without guessing.
    """
    task_id: str
    name: str
    tag: str
    tag_id: str
    start_minute: int               # minutes since local midnight
    end_minute: int
    minutes: float
    start: str
    end: str = ""
    # Every stored interval this block was drawn from, earliest first. A block is
    # a contiguous *run* of work, so dragging it moves the whole run.
    interval_indices: list[int] = field(default_factory=list)
    interval_starts: list[str] = field(default_factory=list)
    interval_ends: list[str] = field(default_factory=list)
    resize_start_max: str = ""   # left edge can't be dragged past this
    resize_end_min: str = ""     # right edge can't be dragged before this
    editable: bool = False
    lock_reason: str = ""        # shown to the user when not editable
    also_tag_ids: list[str] = field(default_factory=list)   # drawn as stripes
    also_tags: list[str] = field(default_factory=list)


@dataclass
class DayRow:
    date: str
    seconds: float
    distractions: int
    distraction_times: list[str]    # "HH:MM", for ticks on the timeline
    deterred_times: list[str]       # "HH:MM", distractions resisted
    by_tag: dict[str, float]
    blocks: list[Block]


@dataclass
class Review:
    start: str
    end: str
    tracked_seconds: float          # union across everything (wall-clock)
    tag_seconds_total: float        # sum of per-tag split totals (the % denominator)
    active_days: int
    tasks_completed: int
    longest_focus: Optional[dict]
    tags: list[TagRow]
    tasks: list[TaskRow]
    days: list[DayRow]
    overruns: list[dict]
    wins: list[dict]
    loose_threads: list[dict]
    no_interval_tasks: int          # tasks with time but no interval data
    day_min_minute: int             # timeline x-axis bounds
    day_max_minute: int
    summary_text: str


# --------------------------------------------------------------------------- #
# Interval helpers
# --------------------------------------------------------------------------- #

def _clip(task: dict, lo: datetime, hi: datetime, now: datetime) -> list[Interval]:
    """Work intervals of ``task`` intersected with [lo, hi). Open ones end now."""
    out: list[Interval] = []
    for iv in task.get("work_intervals", []):
        try:
            start = datetime.fromisoformat(iv["start"])
        except (KeyError, TypeError, ValueError):
            continue
        raw_end = iv.get("end")
        if raw_end:
            try:
                end = datetime.fromisoformat(raw_end)
            except (TypeError, ValueError):
                continue
        else:
            end = now
        if end <= start:
            continue
        start, end = max(start, lo), min(end, hi)
        if end > start:
            out.append((start, end))
    return out


def merge(intervals: list[Interval]) -> list[Interval]:
    """Merge overlapping/touching intervals into a disjoint, sorted list."""
    if not intervals:
        return []
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def union_seconds(intervals: list[Interval]) -> float:
    return sum((e - s).total_seconds() for s, e in merge(intervals))


def weighted_union_seconds(pieces: list[tuple[datetime, datetime, float]]) -> float:
    """Like ``union_seconds``, but each moment counts at the highest weight covering it.

    A tag's split total: its own work has weight 1, work it shares with n-1
    other tags weight 1/n. Where its own work overlaps shared work it already
    has the moment outright, so the max -- not the sum -- is what counts. With
    every weight 1 this is exactly ``union_seconds``.
    """
    events: list[tuple[datetime, int, float]] = []
    for start, end, w in pieces:
        if end > start:
            events += [(start, 1, w), (end, -1, w)]
    events.sort(key=lambda e: e[0])
    active: dict[float, int] = {}
    total = 0.0
    prev: Optional[datetime] = None
    for at, delta, w in events:
        if prev is not None and active:
            total += (at - prev).total_seconds() * max(active)
        active[w] = active.get(w, 0) + delta
        if not active[w]:
            del active[w]
        prev = at
    return total


def _split_by_day(intervals: list[Interval]) -> dict[date, list[Interval]]:
    """Split intervals at midnight so each piece belongs to one calendar day."""
    by_day: dict[date, list[Interval]] = {}
    for start, end in intervals:
        cur = start
        while cur < end:
            midnight = datetime.combine(cur.date() + timedelta(days=1), time.min)
            piece_end = min(end, midnight)
            by_day.setdefault(cur.date(), []).append((cur, piece_end))
            cur = piece_end
    return by_day


def _minute(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def _closed_intervals(task: dict) -> list[tuple[int, datetime, datetime]]:
    """The task's stored intervals as (index, start, end), skipping open ones."""
    out: list[tuple[int, datetime, datetime]] = []
    for i, iv in enumerate(task.get("work_intervals") or []):
        if not isinstance(iv, dict) or not iv.get("end"):
            continue
        try:
            start = datetime.fromisoformat(iv["start"])
            end = datetime.fromisoformat(iv["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if end > start:
            out.append((i, start, end))
    return out


def _block_provenance(
    task: dict, start: datetime, end: datetime, task_is_closed: bool
) -> tuple[list[tuple[int, datetime, datetime]], str]:
    """The stored intervals a drawn piece was built from, or why it's off limits.

    Merging is fine — a run of intervals moves as the unit the user sees. What
    can't be edited is a piece whose ends don't line up with the intervals behind
    it, because then the range or a midnight cut them and there's no honest way to
    map the drag back.
    """
    if not task_is_closed:
        return [], "still open in etime — finish it there first"

    parts = [(i, s, e) for i, s, e in _closed_intervals(task) if s < end and e > start]
    if not parts:
        return [], "no recorded interval behind this block"
    if min(s for _, s, _ in parts) != start or max(e for _, _, e in parts) != end:
        return [], "clipped to this day"

    parts.sort(key=lambda p: p[1])
    return parts, ""


# --------------------------------------------------------------------------- #
# Tag (root-of-tree) resolution
# --------------------------------------------------------------------------- #

def _root_of(task: dict, by_id: dict[str, dict]) -> dict:
    """Walk parent links to the root task, which acts as the high-level tag."""
    seen: set[str] = set()
    cur = task
    while True:
        parent_id = cur.get("parent_task_id")
        if not parent_id or parent_id not in by_id or cur.get("id") in seen:
            return cur
        seen.add(cur.get("id", ""))
        cur = by_id[parent_id]


def _also_roots(task: dict, by_id: dict[str, dict], primary_id: str) -> list[dict]:
    """Roots of every ``also_under`` on the task or its ancestors, minus its own.

    Inherited, so a subtask of a meeting that's also metagrad is metagrad too.
    An id that resolves to nothing (deleted from the log) is skipped rather
    than failing the whole review. The warning is printed, but the launcher
    sends the server's output to /dev/null, so in practice nobody sees it.
    """
    out: list[dict] = []
    seen_ids = {primary_id}
    cur: Optional[dict] = task
    visited: set[str] = set()
    while cur is not None and cur.get("id") not in visited:
        visited.add(cur.get("id", ""))
        for also_id in cur.get("also_under") or []:
            if also_id not in by_id:
                print(f"WARNING: {cur.get('name')!r} is also_under unknown task id {also_id}; ignored")
                continue
            root = _root_of(by_id[also_id], by_id)
            if root.get("id") not in seen_ids:
                seen_ids.add(root.get("id", ""))
                out.append(root)
        cur = by_id.get(cur.get("parent_task_id") or "")
    return out


# --------------------------------------------------------------------------- #
# Formatting
# --------------------------------------------------------------------------- #

def _hm(seconds: float) -> str:
    total = int(round(seconds / 60))
    h, m = divmod(total, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


# --------------------------------------------------------------------------- #
# Main entry point
# --------------------------------------------------------------------------- #

def build_review(
    *,
    history: list[dict],
    active: list[dict],
    dates: list[date],
    distractions_by_day: dict[str, int],
    distraction_times_by_day: Optional[dict[str, list[str]]] = None,
    deterred_times_by_day: Optional[dict[str, list[str]]] = None,
    now: Optional[datetime] = None,
) -> Review:
    """Aggregate everything the weekly-review UI needs for ``dates``."""
    now = now or datetime.now()
    lo = datetime.combine(dates[0], time.min)
    hi = datetime.combine(dates[-1] + timedelta(days=1), time.min)

    all_tasks = list(history) + list(active)
    # Only completed tasks are editable from the dashboard: etime rewrites
    # active.json from memory, so a write to a live task would be clobbered.
    open_ids = {t["id"] for t in active if t.get("id")}
    by_id = {t["id"]: t for t in all_tasks if t.get("id")}
    has_children: set[str] = {
        t["parent_task_id"] for t in all_tasks
        if t.get("parent_task_id") in by_id
    }

    # Tasks with tracked time in the range, plus their clipped intervals.
    clipped: dict[str, list[Interval]] = {}
    in_range: list[dict] = []
    for t in all_tasks:
        ivs = _clip(t, lo, hi, now)
        if ivs:
            clipped[t["id"]] = ivs
            in_range.append(t)

    # Loud about the gap: tasks that completed in the range with no interval
    # data at all (pre-Feb-2026 tracking) are invisible to everything below.
    no_interval_tasks = sum(
        1 for t in history
        if not t.get("work_intervals")
        and (t.get("completed_at") or t.get("created_at", ""))[:10]
        in {d.isoformat() for d in dates}
    )

    # ---- tags ------------------------------------------------------------- #
    tag_intervals: dict[str, list[Interval]] = {}
    tag_names: dict[str, str] = {}
    tag_tasks: dict[str, list[tuple[str, float]]] = {}
    task_tag: dict[str, tuple[str, str]] = {}
    # Tags besides the primary one, as (id, name); empty for almost every task.
    task_also: dict[str, list[tuple[str, str]]] = {}
    # (start, end, weight) per tag, for the split total.
    tag_weighted: dict[str, list[tuple[datetime, datetime, float]]] = {}

    for t in in_range:
        root = _root_of(t, by_id)
        tid, tname = root.get("id", ""), root.get("name", "(untitled)")
        task_tag[t["id"]] = (tid, tname)
        also = [(r.get("id", ""), r.get("name", "(untitled)"))
                for r in _also_roots(t, by_id, tid)]
        task_also[t["id"]] = also
        weight = 1 / (1 + len(also))
        own = union_seconds(clipped[t["id"]])
        for owner_id, owner_name in [(tid, tname)] + also:
            tag_names[owner_id] = owner_name
            tag_intervals.setdefault(owner_id, []).extend(clipped[t["id"]])
            tag_weighted.setdefault(owner_id, []).extend(
                (s, e, weight) for s, e in clipped[t["id"]])
            tag_tasks.setdefault(owner_id, []).append((t.get("name", ""), own))

    tags: list[TagRow] = []
    for tid, ivs in tag_intervals.items():
        top = sorted(tag_tasks[tid], key=lambda x: x[1], reverse=True)[:5]
        full = round(union_seconds(ivs), 1)
        tags.append(TagRow(
            id=tid,
            name=tag_names[tid],
            seconds=full,
            task_count=len(tag_tasks[tid]),
            has_children=tid in has_children,
            top_tasks=[{"name": n, "seconds": round(s, 1)} for n, s in top if s > 0],
            split_seconds=round(weighted_union_seconds(tag_weighted[tid]), 1),
            group=group_of(tag_names[tid]),
            is_category=(by_id.get(tid, {}).get("estimated_seconds")
                         == CATEGORY_ESTIMATE_SECONDS),
        ))
    tags.sort(key=lambda r: r.seconds, reverse=True)

    tracked_seconds = union_seconds([iv for ivs in clipped.values() for iv in ivs])
    tag_seconds_total = sum(t.split_seconds for t in tags)

    # ---- per-task rows ---------------------------------------------------- #
    day_isos = {d.isoformat() for d in dates}
    children_of: dict[str, list[str]] = {}
    for t in in_range:
        parent = t.get("parent_task_id")
        if parent:
            children_of.setdefault(parent, []).append(t["id"])

    def subtree_intervals(task_id: str, seen: Optional[set[str]] = None) -> list[Interval]:
        seen = seen if seen is not None else set()
        if task_id in seen:
            return []
        seen.add(task_id)
        out = list(clipped.get(task_id, []))
        for child in children_of.get(task_id, []):
            out.extend(subtree_intervals(child, seen))
        return out

    tasks: list[TaskRow] = []
    for t in in_range:
        ivs = merge(clipped[t["id"]])
        secs = sum((e - s).total_seconds() for s, e in ivs)
        est = int(t.get("estimated_seconds", 0) or 0)
        amb = t.get("ambitious_seconds")
        lifetime = float(t.get("elapsed_seconds", 0) or 0)
        tid, tname = task_tag[t["id"]]
        tasks.append(TaskRow(
            id=t["id"],
            name=t.get("name", ""),
            tag=tname,
            tag_id=tid,
            seconds=round(secs, 1),
            total_elapsed_seconds=round(lifetime, 1),
            estimated_seconds=est,
            ambitious_seconds=amb,
            accuracy=round(lifetime / est, 3) if est > 0 else 0.0,
            overtime=est > 0 and lifetime > est,
            within_ambitious=amb is not None and lifetime <= amb,
            state=t.get("state", ""),
            is_root=t["id"] == tid,
            parent_task_id=t.get("parent_task_id"),
            backfilled=bool(t.get("backfilled", False)),
            also_tag_ids=[i for i, _ in task_also[t["id"]]],
            also_tags=[n for _, n in task_also[t["id"]]],
            subtree_seconds=round(union_seconds(subtree_intervals(t["id"])), 1),
            first_start=ivs[0][0].isoformat(),
            last_end=ivs[-1][1].isoformat(),
            days=sorted({s.date().isoformat() for s, _ in ivs} & day_isos)
                 or sorted({s.date().isoformat() for s, _ in ivs}),
            created_at=t.get("created_at", ""),
            completed_at=t.get("completed_at") or "",
        ))
    tasks.sort(key=lambda r: r.seconds, reverse=True)

    # ---- days + timeline blocks ------------------------------------------- #
    day_rows: list[DayRow] = []
    day_min, day_max = 24 * 60, 0
    for d in dates:
        blocks: list[Block] = []
        by_tag: dict[str, float] = {}
        day_ivs: list[Interval] = []
        for t in in_range:
            pieces = _split_by_day(merge(clipped[t["id"]])).get(d, [])
            if not pieces:
                continue
            tid, tname = task_tag[t["id"]]
            also = task_also[t["id"]]
            for start, end in pieces:
                dur = (end - start).total_seconds()
                day_ivs.append((start, end))
                # Split, so a day's stack of tags is still as tall as the day.
                for owner_id, _ in [(tid, tname)] + also:
                    by_tag[owner_id] = by_tag.get(owner_id, 0.0) + dur / (1 + len(also))
                if dur >= MIN_BLOCK_SECONDS:
                    parts, lock = _block_provenance(
                        task=t, start=start, end=end,
                        task_is_closed=t["id"] not in open_ids,
                    )
                    # The edges belong to specific intervals: dragging the left
                    # one can't cross the end of the interval that owns it.
                    left = min(parts, key=lambda p: p[1]) if parts else None
                    right = max(parts, key=lambda p: p[2]) if parts else None
                    blocks.append(Block(
                        task_id=t["id"],
                        name=t.get("name", ""),
                        tag=tname,
                        tag_id=tid,
                        start_minute=_minute(start),
                        end_minute=max(_minute(start) + 1, _minute(end) or 24 * 60),
                        minutes=round(dur / 60, 1),
                        start=start.isoformat(),
                        end=end.isoformat(),
                        interval_indices=[i for i, _, _ in parts],
                        interval_starts=[s.isoformat() for _, s, _ in parts],
                        interval_ends=[e.isoformat() for _, _, e in parts],
                        resize_start_max=left[2].isoformat() if left else "",
                        resize_end_min=right[1].isoformat() if right else "",
                        editable=bool(parts),
                        lock_reason=lock,
                        also_tag_ids=[i for i, _ in also],
                        also_tags=[n for _, n in also],
                    ))
        blocks.sort(key=lambda b: b.start_minute)
        for b in blocks:
            day_min = min(day_min, b.start_minute)
            day_max = max(day_max, b.end_minute)
        day_rows.append(DayRow(
            date=d.isoformat(),
            seconds=round(union_seconds(day_ivs), 1),
            distractions=distractions_by_day.get(d.isoformat(), 0),
            distraction_times=(distraction_times_by_day or {}).get(d.isoformat(), []),
            deterred_times=(deterred_times_by_day or {}).get(d.isoformat(), []),
            by_tag={k: round(v, 1) for k, v in by_tag.items()},
            blocks=blocks,
        ))
    if day_max <= day_min:
        day_min, day_max = 8 * 60, 22 * 60
    day_min = max(0, (day_min // 60) * 60)
    day_max = min(24 * 60, -(-day_max // 60) * 60)

    # ---- overruns / wins -------------------------------------------------- #
    # Only tasks that actually finished in the range have a meaningful
    # estimate-vs-actual, and sub-15-min estimates make the ratio pure noise.
    # Backfilled tasks are out too: their "estimate" is just their length.
    finished = [
        t for t in tasks
        if t.completed_at[:10] in day_isos and t.estimated_seconds >= 900 and not t.backfilled
    ]
    overruns = [
        {
            "name": t.name, "tag": t.tag,
            "tag_id": t.tag_id, "also_tag_ids": t.also_tag_ids,
            "elapsed_seconds": t.total_elapsed_seconds,
            "estimated_seconds": t.estimated_seconds,
            "over_seconds": round(t.total_elapsed_seconds - t.estimated_seconds, 1),
            "accuracy": t.accuracy,
        }
        for t in finished if t.total_elapsed_seconds > t.estimated_seconds
    ]
    overruns.sort(key=lambda r: r["over_seconds"], reverse=True)

    wins = [
        {
            "name": t.name, "tag": t.tag,
            "tag_id": t.tag_id, "also_tag_ids": t.also_tag_ids,
            "elapsed_seconds": t.total_elapsed_seconds,
            "estimated_seconds": t.estimated_seconds,
            "ambitious_seconds": t.ambitious_seconds,
            "accuracy": t.accuracy,
            "beat_ambitious": t.within_ambitious,
        }
        for t in finished
        if t.total_elapsed_seconds >= 300
        and (t.within_ambitious or t.total_elapsed_seconds < 0.75 * t.estimated_seconds)
    ]
    wins.sort(key=lambda r: r["accuracy"])

    # ---- loose threads ---------------------------------------------------- #
    loose_threads = [
        {
            "name": t.name, "tag": t.tag, "seconds": t.seconds,
            "tag_id": t.tag_id, "also_tag_ids": t.also_tag_ids,
            "state": t.state, "last_end": t.last_end,
            "estimated_seconds": t.estimated_seconds,
            "total_elapsed_seconds": t.total_elapsed_seconds,
        }
        for t in tasks if t.state != "completed" and t.seconds >= 300
    ]

    # Count every completion in the range, including tasks whose work all
    # happened earlier — otherwise this disagrees with the "Tasks completed"
    # stat card sitting directly above it.
    tasks_completed = sum(
        1 for t in history
        if (t.get("completed_at") or t.get("created_at", ""))[:10] in day_isos
    )
    active_days = sum(1 for d in day_rows if d.seconds > 0)

    longest_focus = None
    for t in in_range:
        for start, end in merge(clipped[t["id"]]):
            dur = (end - start).total_seconds()
            if longest_focus is None or dur > longest_focus["seconds"]:
                longest_focus = {
                    "seconds": round(dur, 1),
                    "name": t.get("name", ""),
                    "start": start.isoformat(),
                }

    review = Review(
        start=dates[0].isoformat(),
        end=dates[-1].isoformat(),
        tracked_seconds=round(tracked_seconds, 1),
        tag_seconds_total=round(tag_seconds_total, 1),
        active_days=active_days,
        tasks_completed=tasks_completed,
        longest_focus=longest_focus,
        tags=tags,
        tasks=tasks,
        days=day_rows,
        overruns=overruns[:8],
        wins=wins[:6],
        loose_threads=loose_threads[:12],
        no_interval_tasks=no_interval_tasks,
        day_min_minute=day_min,
        day_max_minute=day_max,
        summary_text="",
    )
    review.summary_text = _draft_summary(review)
    return review


def _draft_summary(r: Review) -> str:
    """A copy-pasteable skeleton to write the weekly summary on top of."""
    lines: list[str] = [
        f"# {r.start} → {r.end}",
        f"{_hm(r.tracked_seconds)} tracked over {r.active_days} active day(s), "
        f"{r.tasks_completed} task(s) completed.",
        "",
    ]
    for tag in r.tags:
        if r.tag_seconds_total > 0:
            share = f" ({tag.split_seconds / r.tag_seconds_total * 100:.0f}%)"
        else:
            share = ""
        if tag.seconds < 600 and not tag.has_children:
            continue
        split = (f", {_hm(tag.split_seconds)} split with other tags"
                 if round(tag.split_seconds / 60) != round(tag.seconds / 60) else "")
        lines.append(f"## {tag.name} — {_hm(tag.seconds)}{split}{share}")
        for sub in tag.top_tasks:
            if sub["name"] != tag.name and sub["seconds"] >= 300:
                lines.append(f"- {sub['name']} ({_hm(sub['seconds'])})")
        lines.append("")

    small = [t for t in r.tags if t.seconds < 600 and not t.has_children]
    if small:
        lines.append(
            f"## Odds and ends — {_hm(sum(t.seconds for t in small))} across "
            f"{len(small)} small item(s): " + ", ".join(t.name for t in small[:12])
        )
        lines.append("")

    if r.overruns:
        lines.append("## Ran long")
        for o in r.overruns[:5]:
            lines.append(
                f"- {o['name']} — {_hm(o['elapsed_seconds'])} vs "
                f"{_hm(o['estimated_seconds'])} estimated (+{_hm(o['over_seconds'])})"
            )
        lines.append("")
    if r.wins:
        lines.append("## Came in under")
        for w in r.wins[:5]:
            lines.append(
                f"- {w['name']} — {_hm(w['elapsed_seconds'])} vs "
                f"{_hm(w['estimated_seconds'])} estimated"
            )
        lines.append("")
    if r.loose_threads:
        lines.append("## Carrying over")
        for t in r.loose_threads[:8]:
            lines.append(f"- {t['name']} ({_hm(t['seconds'])} this period, {t['state']})")
        lines.append("")
    if r.no_interval_tasks:
        lines.append(
            f"_Note: {r.no_interval_tasks} task(s) in this range have no work-interval "
            f"data and are excluded from every number above._"
        )
    return "\n".join(lines).rstrip() + "\n"


def review_to_dict(r: Review) -> dict:
    return asdict(r)
