#!/usr/bin/env python3
"""etime - Evolved Timer for productivity tracking."""

import sys
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from PyQt6.QtWidgets import QApplication, QMessageBox, QDialog, QVBoxLayout, QLabel
from PyQt6.QtCore import QObject, QTimer, Qt
from PyQt6.QtGui import QFont
from AppKit import NSWorkspace, NSApplication
from Foundation import NSBundle, NSObject
import objc

from models import Task, TaskState
from typing import Optional
from storage import ensure_etime_dir, load_active_tasks, save_active_tasks, append_to_history, remove_last_from_history


# Maximum number of undoable actions retained.
UNDO_BUFFER_SIZE = 5


@dataclass
class UndoAction:
    """A single undoable action, stored on the undo stack (most recent last).

    kind:
        "create"      — task was created; undo removes it.
        "complete"    — task was completed; undo restores it to its original spot.
        "adjust_time" — minutes were added to / removed from a task's time; undo
                        restores the snapshotted intervals, elapsed, and alarm.
    anchor_before_id:
        ID of the task that was immediately before this one in ``self.tasks`` at
        action time (None if it was first). Used to restore the *exact original
        list position* on undo, robust to other tasks shifting around.
    fallback_index:
        Absolute index in ``self.tasks`` at action time, used only if the anchor
        task is no longer present.
    reparented_children:
        For a "complete" action: (child_id, previous_parent_id) pairs for each
        direct child that was promoted up one level when this task was completed.
        Undo restores each child to its recorded previous parent. Storing the
        previous parent (not just the id) keeps undo correct under interleaved
        completions/undos.
    prev_work_intervals:
        For an "adjust_time" action: a deep copy of the task's work_intervals
        before the adjustment, restored on undo. A snapshot is robust to add
        (one interval inserted) and remove (several intervals trimmed/dropped)
        alike.
    prev_last_alarm_level:
        For an "adjust_time" action: the task's alarm level before the change,
        restored on undo (add may raise it to suppress an immediate alarm; remove
        may lower it to re-arm one).
    prev_elapsed_seconds:
        For an "adjust_time" action: the task's elapsed_seconds before the change,
        restored verbatim on undo (a plain recompute can't recover it when the
        backfill was the task's only interval).
    """
    kind: str
    task: Task
    anchor_before_id: Optional[str] = None
    fallback_index: int = -1
    reparented_children: list[tuple[str, Optional[str]]] = field(default_factory=list)
    prev_work_intervals: Optional[list] = None
    prev_last_alarm_level: int = 0
    prev_elapsed_seconds: float = 0.0
from timer_engine import TimerEngine
from overlay import OverlayWindow
from task_dialog import TaskDialog
from search_dialog import SearchDialog
from time_adjust_dialog import TimeAdjustDialog
from hotkeys import HotkeyManager
from task_tree import apply_move, plan_move, subtree_ids
from config import MIN_TASK_MINUTES, MAX_TASK_MINUTES
from config import KEY_N, KEY_P, KEY_C, KEY_Q, KEY_S, KEY_U, KEY_H, KEY_T, KEY_F, KEY_UP, KEY_DOWN, KEY_A, KEY_LEFT, KEY_RIGHT, KEY_G, KEY_SLASH, KEY_E, KEY_W, KEY_EQUAL, KEY_MINUS, DEFAULT_TASK_MINUTES, DETERRED_FILE, CATEGORY_ESTIMATE_SECONDS
from glow import ScreenGlow
from celebration import Celebration
from dock_icon import DockIcon
from config import CELEBRATION_ENABLED, COLOR_GLOW_AMBITIOUS, DOCK_ICON_ENABLED, GLOW_ENABLED
from sounds import (birdsong_playing, start_birdsong, stop_alarm,
                    play_success_sound, play_ambitious_success_sound)
import dashboard


class SleepObserver(NSObject):
    """Observes macOS sleep/wake notifications via NSWorkspace."""

    def init(self):
        self = objc.super(SleepObserver, self).init()
        if self is None:
            return None
        self.on_sleep = None
        self.on_wake = None
        return self

    def handleSleep_(self, notification):
        if self.on_sleep:
            self.on_sleep()

    def handleWake_(self, notification):
        if self.on_wake:
            self.on_wake()


class HelpDialog(QDialog):
    """Simple popup showing all hotkeys."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("etime — Hotkeys")
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )

        layout = QVBoxLayout()
        layout.setSpacing(6)
        layout.setContentsMargins(20, 16, 20, 16)

        hotkeys = [
            ("⌃⌥⌘N", "New task"),
            ("⌃⌥⌘P", "Toggle start / pause"),
            ("⌃⌥⌘W", "Waiting on something external (pauses + starts a wait clock)"),
            ("⌃⌥⌘C", "Complete focused task"),
            ("⌃⌥⌘E", "Edit focused task (name, estimate, ambitious, parent, also under)"),
            ("⌃⌥⌘+", "Add time to focused task"),
            ("⌃⌥⌘−", "Remove time from focused task"),
            ("⌃⌥⌘U", "Undo (last 5 actions)"),
            ("⌃⌥⌘Q", "Quiet the birds (acknowledges the estimate, un-bolds the task)"),
            ("⌃⌥⌘S", "Toggle overlay visibility"),
            ("⌃⌥⌘H", "Toggle this help"),
            ("⌃⌥⌘/", "Search, jump, or create task"),
            ("⌃⌥⌘T", "Toggle subtask (of task above)"),
            ("⌃⌥⌘F", "Fold / unfold subtasks"),
            ("⌃⌥⌘A", "Toggle show all (stashed tasks)"),
            ("⇧⌃⌥⌘→", "Stash focused task"),
            ("⇧⌃⌥⌘←", "Unstash focused task"),
            ("⌃⌥⌘↑", "Focus previous task"),
            ("⌃⌥⌘↓", "Focus next task"),
        ]

        mono = QFont("Menlo", 13)
        for key, desc in hotkeys:
            label = QLabel(f"{key}    {desc}")
            label.setFont(mono)
            layout.addWidget(label)

        self.setLayout(layout)
        self.adjustSize()


class AppController(QObject):
    """Main application controller."""

    def __init__(self):
        super().__init__()

        # State
        self.tasks = []
        self.overlay = None
        self.timer_engine = None
        self.hotkey_manager = None
        self.task_dialog = None
        self.overlay_visible = True  # Track overlay visibility
        self.active_alarms = set()  # Track which tasks have active alarms
        # The screen-edge glow that goes with the bird (None when switched off).
        self.glow: Optional[ScreenGlow] = ScreenGlow(self) if GLOW_ENABLED else None
        # The pixel confetti for a completed task (None when switched off).
        self.celebration: Optional[Celebration] = Celebration(self) if CELEBRATION_ENABLED else None
        self.previous_app = None  # Track previously focused app for focus restoration
        # Undo stack of recent actions (most recent last), capped at UNDO_BUFFER_SIZE.
        self.undo_stack: deque[UndoAction] = deque(maxlen=UNDO_BUFFER_SIZE)
        self._auto_paused_tasks: set = set()  # Task IDs paused due to sleep
        self.show_all_mode: bool = False  # Toggle visibility of stashed tasks
        # Text captured when a creation is undone, restored into the next dialog.
        self._pending_prefill: Optional[dict] = None

        # Initialize
        self._initialize()

    def _initialize(self):
        """Initialize application components."""
        # Ensure data directory exists
        ensure_etime_dir()

        # Load active tasks
        self.tasks = load_active_tasks()
        print(f"Loaded {len(self.tasks)} active tasks")

        # Create overlay window
        self.overlay = OverlayWindow(self.tasks, self)
        self.overlay.show()

        # The Dock icon: a little alarm clock wearing whatever face the footer is
        # showing. With the footer off (or no portraits) its dial is plain.
        self.dock_icon: Optional[DockIcon] = None
        if DOCK_ICON_ENABLED:
            self.dock_icon = DockIcon(self)
            if self.overlay.buddy is not None:
                self.dock_icon.set_face(self.overlay.buddy.face)
                self.overlay.buddy.face_changed.connect(self.dock_icon.set_face)

        # Create timer engine
        self.timer_engine = TimerEngine(self.tasks)
        self.timer_engine.tick.connect(self._on_timer_tick)
        self.timer_engine.alarm.connect(self._on_alarm)
        self.timer_engine.ambitious_passed.connect(self._on_ambitious_passed)
        self.timer_engine.start()

        # Create task dialog (reused for each new task)
        self.task_dialog = TaskDialog()
        self.task_dialog.task_submitted.connect(self._on_task_submitted)

        # Setup hotkey manager
        self.hotkey_manager = HotkeyManager()
        self.hotkey_manager.register(KEY_N, self.new_task)
        self.hotkey_manager.register(KEY_P, self.toggle_start_pause)  # Toggle start/pause
        self.hotkey_manager.register(KEY_C, self.complete_task)
        self.hotkey_manager.register(KEY_S, self.toggle_overlay)  # Minimize/show overlay
        self.hotkey_manager.register(KEY_UP, self.focus_up)
        self.hotkey_manager.register(KEY_DOWN, self.focus_down)
        self.hotkey_manager.register(KEY_Q, self.dismiss_alarm)
        self.hotkey_manager.register(KEY_U, self.undo)
        self.hotkey_manager.register(KEY_H, self.show_help)
        self.hotkey_manager.register(KEY_T, self.toggle_subtask)
        self.hotkey_manager.register(KEY_F, self.toggle_collapse)
        self.hotkey_manager.register(KEY_RIGHT, self.stash_task, shift=True)
        self.hotkey_manager.register(KEY_LEFT, self.unstash_task, shift=True)
        self.hotkey_manager.register(KEY_A, self.toggle_show_all)
        self.hotkey_manager.register(KEY_G, self.log_deterred)
        self.hotkey_manager.register(KEY_SLASH, self.open_search)
        self.hotkey_manager.register(KEY_E, self.edit_task)
        self.hotkey_manager.register(KEY_W, self.toggle_waiting)
        # ⌃⌥⌘+ adds time, ⌃⌥⌘− removes it; register both the shifted and bare
        # variants of each key so a fumbled Shift still works.
        self.hotkey_manager.register(KEY_EQUAL, self.add_time)
        self.hotkey_manager.register(KEY_EQUAL, self.add_time, shift=True)
        self.hotkey_manager.register(KEY_MINUS, self.subtract_time)
        self.hotkey_manager.register(KEY_MINUS, self.subtract_time, shift=True)

        if not self.hotkey_manager.start():
            # Show error dialog if hotkeys fail
            QMessageBox.critical(
                None,
                "Accessibility Permissions Required",
                "etime needs Accessibility permissions to work.\n\n"
                "Please enable etime in:\n"
                "System Settings → Privacy & Security → Accessibility\n\n"
                "Then restart the app."
            )
            sys.exit(1)

        # Periodic health check for event tap (recovers from Spotify-style conflicts)
        self.hotkey_health_timer = QTimer()
        self.hotkey_health_timer.timeout.connect(self.hotkey_manager.check_and_repair)
        self.hotkey_health_timer.start(3000)  # Check every 3 seconds

        # Setup help dialog (kept as instance to prevent GC)
        self.help_dialog = HelpDialog()

        # Setup search dialog (kept as instance to prevent GC)
        self.search_dialog = SearchDialog()
        self.search_dialog.task_selected.connect(self._on_search_selected)
        self.search_dialog.create_task_requested.connect(self._on_search_create)

        # Setup edit dialog: the new-task form in edit mode (kept as instance to prevent GC)
        self.edit_dialog = TaskDialog(edit_mode=True)
        self.edit_dialog.task_edited.connect(self._on_task_edited)
        # Task being edited, and the estimate/ambitious minutes its form opened
        # with -- a field left at its prefill keeps the task's exact seconds.
        self._editing_task_id: Optional[str] = None
        self._edit_prefill_minutes: tuple[int, int] = (0, 0)

        # Setup time-adjust dialog (kept as instance to prevent GC)
        self.time_adjust_dialog = TimeAdjustDialog()
        self.time_adjust_dialog.minutes_submitted.connect(self._on_time_adjust_submitted)
        # Id of the task currently being time-adjusted (set when the dialog opens).
        self._time_adjust_task_id: Optional[str] = None

        # Setup sleep/wake observer
        self._sleep_observer = SleepObserver.alloc().init()
        self._sleep_observer.on_sleep = self._on_sleep
        self._sleep_observer.on_wake = self._on_wake
        nc = NSWorkspace.sharedWorkspace().notificationCenter()
        nc.addObserver_selector_name_object_(
            self._sleep_observer, 'handleSleep:',
            'NSWorkspaceWillSleepNotification', None)
        nc.addObserver_selector_name_object_(
            self._sleep_observer, 'handleWake:',
            'NSWorkspaceDidWakeNotification', None)
        print("Sleep/wake observer registered")

        # Launch dashboard server
        dashboard.launch()

        print("Application initialized successfully")

    def _on_timer_tick(self):
        """Handle timer tick: update overlay display."""
        self.overlay.update_display()
        # The birdsong loops, so it must never outlive its reason. Whatever path
        # a task leaves by (undo, a script, an edit), this catches it.
        if birdsong_playing() and not self._birdsong_has_a_reason():
            print("No running task is past an unacknowledged estimate - quieting the birds")
            self.active_alarms.clear()
            stop_alarm()

    def _birdsong_has_a_reason(self) -> bool:
        """True while some running task has an estimate crossing nobody has acknowledged."""
        return any(t.id in self.active_alarms and t.state == TaskState.ONGOING
                   for t in self.tasks)

    def _on_ambitious_passed(self, task_id: str) -> None:
        """A task's clock just crossed its ambitious time: a green glow, and nothing else."""
        task = next((t for t in self.tasks if t.id == task_id), None)
        if task is None:
            return
        print(f"Task '{task.name}' passed its ambitious time")
        if self.glow is not None:
            self.glow.pulse(color=COLOR_GLOW_AMBITIOUS)

    def _on_alarm(self, task_id: str, level: int):
        """Handle alarm trigger."""
        # Find task
        task = next((t for t in self.tasks if t.id == task_id), None)
        if not task:
            return

        print(f"Task '{task.name}' reached {level}x its estimate")

        # Track it: the task stays bold until acknowledged (⌃⌥⌘Q, pause, complete)
        self.active_alarms.add(task_id)

        # Quiet birdsong starts and keeps looping until it's acknowledged (⌃⌥⌘Q,
        # pause, complete) -- a single phrase is too easy to miss from across the
        # room. The edges of the screen glow once and the footer says a word. If
        # birds are already singing for an earlier crossing, they carry on.
        visitor = start_birdsong()
        if self.glow is not None:
            self.glow.pulse()  # amber
        if self.overlay.buddy is not None:
            self.overlay.buddy.say_overtime(visitor=visitor)

        # Update overlay to show bolded task
        self.overlay.update_display()

        # Save state (alarm level was updated in timer engine)
        save_active_tasks(self.tasks)

    def _category_insert_index(self, task: Task) -> Optional[int]:
        """Where a new category tag belongs: just past the last existing one.

        Returns None when ``task`` isn't a category tag, or when there is no
        existing one to anchor to — in both cases the caller appends as before.

        Relies on the invariant the rest of this file maintains: a subtree is a
        contiguous run headed by its root, so everything after the anchor root
        that still has a parent belongs to the anchor's subtree.
        """
        if task.parent_task_id is not None:
            return None
        if task.estimated_seconds != CATEGORY_ESTIMATE_SECONDS:
            return None

        last_category = None
        for i, t in enumerate(self.tasks):
            if t.parent_task_id is None and t.estimated_seconds == CATEGORY_ESTIMATE_SECONDS:
                last_category = i
        if last_category is None:
            return None

        idx = last_category + 1
        while idx < len(self.tasks) and self.tasks[idx].parent_task_id is not None:
            idx += 1
        return idx

    def new_task(self, suppress_parent: bool = False):
        """Handle new task hotkey.

        suppress_parent: when True, do not pre-fill the focused task as parent
        context (used by the search "create new task" path, which should make a
        top-level task rather than silently nesting under whatever is focused).
        """
        print("New task hotkey pressed")

        # Store previously focused app for focus restoration
        self.previous_app = NSWorkspace.sharedWorkspace().frontmostApplication()

        self.task_dialog.reset()

        # Provide all active tasks so a manually-typed parent name can resolve.
        self.task_dialog.set_available_parents(
            [(t.name, t.id) for t in self.tasks]
        )

        # Pass focused task as potential parent for subtask checkbox
        focused = self.overlay.get_focused_task()
        if focused and not suppress_parent:
            self.task_dialog.set_parent_context(
                parent_name=focused.name, parent_task_id=focused.id
            )

        # Restore any text stashed by undoing a creation (see _undo_creation).
        if self._pending_prefill is not None:
            self.task_dialog.prefill(**self._pending_prefill)
            self._pending_prefill = None

        self.task_dialog.show()
        self.task_dialog.raise_()  # Bring to front
        self.task_dialog.activateWindow()  # Activate and focus
        self.task_dialog.name_input.setFocus()  # Ensure name field has focus

    def _unfold_ancestors(self, task: Task) -> None:
        """Un-collapse every ancestor of ``task`` so the task is not folded away."""
        by_id = {t.id: t for t in self.tasks}
        seen: set = set()
        cur = task
        while cur.parent_task_id and cur.parent_task_id in by_id:
            if cur.parent_task_id in seen:
                break
            seen.add(cur.parent_task_id)
            parent = by_id[cur.parent_task_id]
            parent.is_collapsed = False
            cur = parent

    def _on_task_submitted(self, name: str, minutes: int, ambitious_minutes: int,
                           parent_task_id: str, start_iso: str = "", end_iso: str = "",
                           also_under: Optional[list[str]] = None):
        """Handle task submission from dialog.

        With a start/end the task is backdated: the work already happened, so it
        arrives paused with that stretch on the clock rather than starting a
        timer. It's deliberately *not* completed — filing it is a separate
        decision from finishing it, and plenty of backdated work is still open.
        """
        ambitious_str = f", ambitious={ambitious_minutes}" if ambitious_minutes > 0 else ""
        parent_str = f", subtask of {parent_task_id[:8]}" if parent_task_id else ""
        backdated = bool(start_iso and end_iso)
        when_str = f", backdated {start_iso[11:16]}-{end_iso[11:16]}" if backdated else ""
        print(f"Creating new task: {name}, {minutes} min{ambitious_str}{parent_str}{when_str}")
        print(f"Before task creation: {len(self.tasks)} tasks")

        # Create task
        task = Task(
            id="",  # Will be auto-generated
            name=name,
            estimated_seconds=minutes * 60,
            ambitious_seconds=ambitious_minutes * 60 if ambitious_minutes > 0 else None,
            state=TaskState.PAUSED if backdated else TaskState.ONGOING,  # else auto-start
            started_at=start_iso if backdated else datetime.now().isoformat(),
            parent_task_id=parent_task_id or None,
            also_under=list(also_under or []),
        )
        if backdated:
            elapsed = (datetime.fromisoformat(end_iso)
                       - datetime.fromisoformat(start_iso)).total_seconds()
            task.elapsed_seconds = elapsed
            task.work_intervals = [{"start": start_iso, "end": end_iso}]
            # An already-overrun backdated task would otherwise fire its alarm the
            # moment you resume it, for time you spent before it existed.
            task.last_alarm_level = 1 if task.is_overtime else 0
        else:
            task.start_interval()

        # Determine insertion position: right after parent if subtask, else end
        if parent_task_id:
            parent_idx = next(
                (i for i, t in enumerate(self.tasks) if t.id == parent_task_id), None
            )
            if parent_idx is not None:
                # Insert right after parent (and after any existing subtasks of that parent)
                insert_idx = parent_idx + 1
                while (insert_idx < len(self.tasks)
                       and self.tasks[insert_idx].parent_task_id == parent_task_id):
                    insert_idx += 1
                self.tasks.insert(insert_idx, task)
                # If the parent (or any ancestor) is folded, unfold the chain so
                # the new subtask appears inside its section in the right spot
                # instead of getting stranded at the bottom.
                self._unfold_ancestors(task)
                self.overlay.sync_visible_widgets()
                new_index = insert_idx
            else:
                # Parent not found, append at end
                self.tasks.append(task)
                self.overlay.add_task(task)
                new_index = len(self.tasks) - 1
        else:
            insert_idx = self._category_insert_index(task)
            if insert_idx is None:
                self.tasks.append(task)
                self.overlay.add_task(task)
                new_index = len(self.tasks) - 1
            else:
                self.tasks.insert(insert_idx, task)
                self.overlay.sync_visible_widgets()
                new_index = insert_idx

        print(f"After task creation: {len(self.tasks)} tasks (inserted at {new_index})")

        # Always focus the new task (convert to visible index)
        visible = self.overlay._visible_tasks()
        visible_index = next(
            (i for i, t in enumerate(visible) if t.id == task.id),
            len(visible) - 1
        )
        self.overlay.focused_index = visible_index
        self.overlay.update_display()
        print(f"Set focused index to {visible_index}")

        # Ensure overlay is visible
        if not self.overlay_visible:
            self.overlay.show()
            self.overlay.position_at_top_right()
            self.overlay_visible = True
            print("Overlay shown for new task")

        # Track for undo
        self.undo_stack.append(UndoAction(kind="create", task=task))

        # Save
        save_active_tasks(self.tasks)
        print("Task saved successfully")

        # Restore focus to previous app
        if self.previous_app:
            self.previous_app.activateWithOptions_(1)  # NSApplicationActivateIgnoringOtherApps
            self.previous_app = None
            print("Focus restored to previous app")

    def toggle_start_pause(self):
        """Toggle between start and pause for focused task."""
        task = self.overlay.get_focused_task()
        if not task:
            print("No task focused")
            return

        if task.state == TaskState.ONGOING:
            # Currently running, so pause it
            self.pause_task()
        else:
            # Currently paused or backlog, so start it
            self.start_task()

    def start_task(self):
        """Handle start/resume task hotkey."""
        task = self.overlay.get_focused_task()
        if not task:
            print("No task focused")
            return

        print(f"Starting task: {task.name}")

        # Picking it back up answers whatever it was waiting on.
        if task.waiting_since:
            task.waiting_since = None

        # Set state to ONGOING
        task.state = TaskState.ONGOING

        # Set started_at if not already set
        if not task.started_at:
            task.started_at = datetime.now().isoformat()

        task.start_interval()

        # Update display
        self.overlay.update_display()

        # Save
        save_active_tasks(self.tasks)

    def pause_task(self):
        """Handle pause task hotkey."""
        task = self.overlay.get_focused_task()
        if not task:
            print("No task focused")
            return

        print(f"Pausing task: {task.name}")

        # Pausing acknowledges the task's chime. The level it reached is kept:
        # a chime marks crossing the estimate once, so resuming doesn't sound it
        # again (the looping alarm used to re-fire here, since pausing was a way
        # to shut it up without dismissing it).
        if task.id in self.active_alarms:
            self.active_alarms.discard(task.id)
            if len(self.active_alarms) == 0:
                stop_alarm()

        task.end_interval()

        # Set state to PAUSED
        task.state = TaskState.PAUSED

        # Update display
        self.overlay.update_display()

        # Save
        save_active_tasks(self.tasks)

    def toggle_waiting(self):
        """Mark the focused task as blocked on something external, or clear it.

        A paused task tells you nothing about *why* it's parked. This separates
        "I stopped working on it" from "it can't move until someone else does",
        and starts a clock so a week-old wait is visible as one.
        """
        task = self.overlay.get_focused_task()
        if not task:
            print("No task focused")
            return

        if task.waiting_since:
            task.waiting_since = None
            print(f"No longer waiting: {task.name}")
        else:
            # Waiting implies parked — a task can't be running and blocked.
            if task.state == TaskState.ONGOING:
                self.pause_task()
            task.waiting_since = datetime.now().isoformat()
            print(f"Waiting on something external: {task.name}")

        self.overlay.update_display()
        save_active_tasks(self.tasks)

    def _confirm_completing_category(self, task: Task) -> bool:
        """Ask before filing away a category tag that still has work under it.

        Completing a task promotes its children up one level, which is right for
        a real task and destructive for a category root: the whole group lands at
        top level and the header disappears. It's also silent, and easy to do by
        accident on a folded header, where the row you can see *is* the category.
        """
        if task.parent_task_id is not None or task.estimated_seconds != CATEGORY_ESTIMATE_SECONDS:
            return True
        children = [t for t in self.tasks if t.parent_task_id == task.id]
        if not children:
            return True

        # A message box on a background app opens without keyboard focus on
        # macOS, so a confirmation nobody can answer is worse than none at all.
        previous_app = NSWorkspace.sharedWorkspace().frontmostApplication()
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Complete a category?")
        box.setText(f"'{task.name}' is a category with "
                    f"{len(children)} task{'s' if len(children) != 1 else ''} under it.")
        box.setInformativeText(
            f"Completing it files the header away and moves {'them' if len(children) != 1 else 'it'} "
            f"up to the top level.\n\nTo put the category aside without breaking it up, "
            f"stash it instead (⌃⌥⌘⇧→)."
        )
        complete_button = box.addButton("Complete it", QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.exec()

        if previous_app:
            previous_app.activateWithOptions_(1)  # NSApplicationActivateIgnoringOtherApps

        confirmed = box.clickedButton() is complete_button
        if not confirmed:
            print(f"Cancelled completing category '{task.name}'")
        return confirmed

    def complete_task(self):
        """Handle complete task hotkey."""
        task = self.overlay.get_focused_task()
        if not task:
            print("No task focused")
            return

        if not self._confirm_completing_category(task):
            return

        print(f"Completing task: {task.name}")

        # Get task_id and full-list position early (for undo). We anchor to the
        # task immediately before this one so undo restores the exact original
        # position even if other tasks have shifted.
        task_id = task.id
        full_index = self.tasks.index(task)
        anchor_before_id = self.tasks[full_index - 1].id if full_index > 0 else None

        # Check if this task has an active alarm - auto-quiet it
        had_alarm = task_id in self.active_alarms
        if had_alarm:
            print(f"Task had active alarm - auto-quieting")
            self.active_alarms.discard(task_id)

            # If this was the last active alarm, stop the sound
            if len(self.active_alarms) == 0:
                stop_alarm()
                print("All alarms cleared - sound stopped")

        # Promote direct children up exactly one level: re-parent them to this
        # task's own parent. Without this, a completed task's children become
        # orphans that render as top-level — so a grandchild would jump up two
        # levels when its immediate parent is completed. Record each child's
        # previous parent so undo can restore the links.
        reparented_children: list[tuple[str, Optional[str]]] = []
        for child in self.tasks:
            if child.parent_task_id == task_id:
                reparented_children.append((child.id, child.parent_task_id))
                child.parent_task_id = task.parent_task_id

        # Save state for undo (before modifying)
        self.undo_stack.append(UndoAction(
            kind="complete",
            task=task,
            anchor_before_id=anchor_before_id,
            fallback_index=full_index,
            reparented_children=reparented_children,
        ))

        task.end_interval()

        # Set state to COMPLETED
        task.state = TaskState.COMPLETED
        task.completed_at = datetime.now().isoformat()
        # Nothing is waiting on a finished task — don't carry the marker into history.
        task.waiting_since = None

        # Append to history
        append_to_history(task)

        # Remove from active tasks
        self.tasks.remove(task)

        # Persist immediately. The removal animation's callback also saves, but it
        # is skipped when the widget can't be found (e.g. a folded-away task), so
        # save here to guarantee the re-parenting reaches disk.
        save_active_tasks(self.tasks)

        # Update focus index if needed (use visible task count)
        visible_count = len(self.overlay._visible_tasks())
        if self.overlay.focused_index >= visible_count and visible_count > 0:
            self.overlay.focused_index = visible_count - 1
        elif visible_count == 0:
            self.overlay.focused_index = -1

        # Determine if task was completed within ambitious time
        completed_in_ambitious = (
            task.ambitious_seconds is not None
            and task.elapsed_seconds <= task.ambitious_seconds
        )

        # A jingle and pixel confetti; the big version of both inside the ambitious time
        if completed_in_ambitious:
            print(f"Completed within ambitious time! ({task.elapsed_seconds:.0f}s <= {task.ambitious_seconds}s)")
            play_ambitious_success_sound()
        else:
            play_success_sound()
        self._celebrate(task_id=task_id, strong=completed_in_ambitious)

        # Remove from overlay with appropriate animation
        def on_removed():
            save_active_tasks(self.tasks)
            self.overlay.update_display()

        if completed_in_ambitious:
            self.overlay.remove_task_with_green_flash(task_id, callback=on_removed)
        else:
            self.overlay.remove_task(task_id, callback=on_removed)

    def _celebrate(self, *, task_id: str, strong: bool) -> None:
        """Confetti from the completed task's row (call before the row is removed)."""
        if self.celebration is None:
            return
        # A task folded away under a collapsed parent has no row of its own, so
        # its confetti comes from the middle of the overlay instead.
        origin = self.overlay.task_row_center(task_id)
        if origin is None:
            origin = self.overlay.frameGeometry().center()
        try:
            shown = self.celebration.celebrate(origin=origin, strong=strong)
        except ValueError as error:
            # Never let the party take the completion down with it.
            print(f"ERROR: no celebration: {error}")
            return
        print(f"Celebration: {shown}{' (the big one)' if strong else ''}")

    def focus_up(self):
        """Handle focus up hotkey."""
        print("Focus up")
        self.overlay.move_focus(-1)

    def focus_down(self):
        """Handle focus down hotkey."""
        print("Focus down")
        self.overlay.move_focus(1)

    def dismiss_alarm(self):
        """Handle dismiss alarm hotkey - quiet all active alarms."""
        print(f"Dismissing {len(self.active_alarms)} alarm(s)")
        self.active_alarms.clear()
        stop_alarm()
        # Update overlay to remove bold from tasks
        self.overlay.update_display()

    def is_task_alarmed(self, task_id: str) -> bool:
        """Check if a task has an active alarm."""
        return task_id in self.active_alarms

    def toggle_overlay(self):
        """Toggle overlay visibility (minimize/show)."""
        if self.overlay_visible:
            self.overlay.hide()
            self.overlay_visible = False
            print("Overlay hidden")
        else:
            self.overlay.show()
            self.overlay.position_at_top_right()  # Reposition when showing
            self.overlay_visible = True
            print("Overlay shown")

    def undo(self):
        """Undo the most recent action (creation or completion), LIFO.

        Up to UNDO_BUFFER_SIZE actions can be undone in reverse order.
        """
        if not self.undo_stack:
            print("Nothing to undo")
            return

        action = self.undo_stack.pop()
        if action.kind == "create":
            self._undo_creation(action)
        elif action.kind == "complete":
            self._undo_completion(action)
        elif action.kind == "adjust_time":
            self._undo_adjust_time(action)
        else:
            print(f"Unknown undo action kind: {action.kind}")

    def _reinsertion_index(self, action: UndoAction) -> int:
        """Compute the index in self.tasks to restore a task to its original spot.

        Prefers inserting right after the anchor task (the task it originally
        followed); falls back to the stored absolute index if the anchor is gone.
        """
        if action.anchor_before_id is not None:
            anchor_idx = next(
                (i for i, t in enumerate(self.tasks) if t.id == action.anchor_before_id),
                None,
            )
            if anchor_idx is not None:
                return anchor_idx + 1
        # No anchor stored (was first task) or anchor no longer present:
        # fall back to the absolute index, clamped to the current list.
        return min(max(action.fallback_index, 0), len(self.tasks))

    def _undo_creation(self, action: UndoAction):
        """Undo a task creation — removes the task and restores its text.

        The name/time/ambitious the user typed are stashed so the next New Task
        dialog (which we reopen immediately) comes back pre-filled for editing.
        """
        task = action.task
        print(f"Undoing creation of: {task.name}")

        # Stash the typed values to restore into the reopened dialog.
        self._pending_prefill = {
            "name": task.name,
            "minutes": max(1, task.estimated_seconds // 60) if task.has_estimate else 0,
            "ambitious_minutes": (task.ambitious_seconds // 60) if task.ambitious_seconds else 0,
            "also": self._also_under_text(task),
        }

        # End any open interval
        if task.work_intervals and task.work_intervals[-1]["end"] is None:
            task.end_interval()

        # Remove from task list and overlay
        if task in self.tasks:
            self.tasks.remove(task)
        self.overlay.remove_task(task.id)

        # Adjust focus
        visible = self.overlay._visible_tasks()
        if visible:
            self.overlay.focused_index = min(self.overlay.focused_index, len(visible) - 1)
        else:
            self.overlay.focused_index = -1
        self.overlay.update_display()

        save_active_tasks(self.tasks)
        print(f"Task '{task.name}' removed")

        # Reopen the dialog so the restored text is right there to re-edit.
        self.new_task()

    def _undo_adjust_time(self, action: UndoAction):
        """Undo an add/remove-time — restores the snapshotted intervals and state."""
        task = action.task
        print(f"Undoing time adjustment on: {task.name}")

        # Restore a fresh copy of the pre-adjustment intervals (fresh so a later
        # redo/undo can't alias the stored snapshot).
        if action.prev_work_intervals is not None:
            task.work_intervals = [dict(iv) for iv in action.prev_work_intervals]

        task.last_alarm_level = action.prev_last_alarm_level
        # Restore the exact prior elapsed. A recompute would be wrong when the
        # only interval was the one added (compute_elapsed would then fall back to
        # the now-stale elapsed_seconds).
        task.elapsed_seconds = action.prev_elapsed_seconds

        save_active_tasks(self.tasks)
        self.overlay.update_display()
        print(f"Restored time on '{task.name}'")

    def _undo_completion(self, action: UndoAction):
        """Undo a task completion — restores the task to its original position."""
        task = action.task
        print(f"Undoing completion of: {task.name}")

        # Remove from history. Completions append to history.jsonl in order and
        # the undo stack pops LIFO, so the matching entry is always the last line.
        if not remove_last_from_history(task.id):
            print("Failed to remove from history - undo aborted")
            # Put the action back so the user can retry / undo something else.
            self.undo_stack.append(action)
            return

        # Restore task state
        task.state = TaskState.ONGOING
        task.completed_at = None
        task.start_interval()

        # Restore any children that were promoted up a level on completion, back
        # to their recorded previous parent (this task, in the normal case).
        if action.reparented_children:
            prev_parent = dict(action.reparented_children)
            for child in self.tasks:
                if child.id in prev_parent:
                    child.parent_task_id = prev_parent[child.id]

        # Re-insert at original position (anchored to the task it followed).
        insert_index = self._reinsertion_index(action)
        self.tasks.insert(insert_index, task)

        # Re-add to overlay (insert_task derives the visible layout slot by id).
        self.overlay.insert_task(task, insert_index)

        # Set focus to restored task (convert to visible index)
        visible = self.overlay._visible_tasks()
        visible_index = next(
            (i for i, t in enumerate(visible) if t.id == task.id),
            len(visible) - 1
        )
        self.overlay.focused_index = visible_index
        self.overlay.update_display()

        # Save active tasks
        save_active_tasks(self.tasks)

        print(f"Task '{task.name}' restored")

    def toggle_subtask(self):
        """Toggle focused task as subtask of the task directly above it."""
        task = self.overlay.get_focused_task()
        if not task:
            print("No task focused")
            return

        visible = self.overlay._visible_tasks()
        idx = self.overlay.focused_index
        if task.parent_task_id:
            # Already a subtask — remove the link
            task.parent_task_id = None
            print(f"Removed subtask link from '{task.name}'")
        else:
            # Become a subtask of the task above (in visible list)
            if idx <= 0:
                print("No task above to use as parent")
                return
            parent = visible[idx - 1]
            task.parent_task_id = parent.id
            print(f"'{task.name}' is now a subtask of '{parent.name}'")

        save_active_tasks(self.tasks)
        self.overlay.update_display()

    def toggle_collapse(self):
        """Fold/unfold the focused task's subtree (⌃⌥⌘F).

        Only meaningful for a task that has subtasks; folding hides its whole
        descendant subtree from the overlay. Focus stays on the parent task.
        """
        task = self.overlay.get_focused_task()
        if not task:
            print("No task focused")
            return

        if not self.overlay._has_children(task):
            print("No subtasks to fold")
            return

        # Overlay flips is_collapsed and animates only the affected subtree.
        self.overlay.toggle_collapse(task)
        print(f"{'Folded' if task.is_collapsed else 'Unfolded'} subtasks of '{task.name}'")

        save_active_tasks(self.tasks)

    def stash_task(self):
        """Stash the focused task — hide from default view. Only paused tasks can be stashed."""
        task = self.overlay.get_focused_task()
        if not task or task.is_stashed:
            return

        if task.state == TaskState.ONGOING:
            print("Cannot stash an ongoing task — pause it first")
            return

        print(f"Stashing task: {task.name}")
        task.is_stashed = True

        if self.show_all_mode:
            # In show-all mode, just update appearance (no swipe away)
            self.overlay.update_display()
        else:
            # In normal mode, animate out and adjust focus
            visible = self.overlay._visible_tasks()
            if len(visible) > 0:
                self.overlay.focused_index = min(self.overlay.focused_index, len(visible) - 1)
            else:
                self.overlay.focused_index = -1
            self.overlay.stash_task_widget(task.id)
            self.overlay.update_display()

        save_active_tasks(self.tasks)

    def unstash_task(self):
        """Unstash the focused task (only in show-all mode)."""
        if not self.show_all_mode:
            print("Can only unstash in show-all mode")
            return

        task = self.overlay.get_focused_task()
        if not task or not task.is_stashed:
            return

        print(f"Unstashing task: {task.name}")
        task.is_stashed = False
        self.overlay.update_display()
        save_active_tasks(self.tasks)

    def toggle_show_all(self):
        """Toggle visibility of stashed tasks."""
        self.show_all_mode = not self.show_all_mode
        self.overlay.show_all = self.show_all_mode
        self.overlay.rebuild_widgets()
        print(f"Show all: {self.show_all_mode}")

    def log_deterred(self):
        """Log a deterred distraction (⌃⌥⌘G)."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        DETERRED_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(DETERRED_FILE, "a") as f:
            f.write(timestamp + "\n")
        print(f"Deterred distraction logged: {timestamp}")

    def _on_sleep(self):
        """Pause all ongoing tasks when Mac goes to sleep."""
        print("System going to sleep — auto-pausing tasks")

        # Stop any active alarms
        if self.active_alarms:
            self.active_alarms.clear()
            stop_alarm()

        # Pause all ongoing tasks and remember which ones we paused
        self._auto_paused_tasks = set()
        for task in self.tasks:
            if task.state == TaskState.ONGOING:
                task.end_interval()
                task.state = TaskState.PAUSED
                self._auto_paused_tasks.add(task.id)

        if self._auto_paused_tasks:
            save_active_tasks(self.tasks)
            self.overlay.update_display()
            print(f"Auto-paused {len(self._auto_paused_tasks)} task(s)")

    def _on_wake(self):
        """Resume auto-paused tasks when Mac wakes."""
        print("System woke — resuming auto-paused tasks")

        # Force-recreate the event tap — macOS often silently kills it across sleep
        self.hotkey_manager.force_recreate()

        resumed = 0
        for task in self.tasks:
            if task.id in self._auto_paused_tasks and task.state == TaskState.PAUSED:
                task.state = TaskState.ONGOING
                task.start_interval()
                resumed += 1

        self._auto_paused_tasks = set()

        if resumed > 0:
            save_active_tasks(self.tasks)
            self.overlay.update_display()
            print(f"Resumed {resumed} auto-paused task(s)")

    def open_search(self):
        """Open the centered task-search popup (⌃⌥⌘/).

        Opens even with no tasks: typing a name and pressing Enter with no match
        offers to create a new task with that name.
        """
        self.previous_app = NSWorkspace.sharedWorkspace().frontmostApplication()
        self.search_dialog.set_tasks(self.tasks)
        self.search_dialog.show()
        self.search_dialog.raise_()
        self.search_dialog.activateWindow()
        self.search_dialog.search_input.setFocus()

    def _on_search_selected(self, task_id: str):
        """Jump to a task chosen in the search popup.

        Unfolds any collapsed ancestor sections (and reveals the task if it was
        stashed) so the selected task becomes visible and focused.
        """
        task = next((t for t in self.tasks if t.id == task_id), None)
        if task is None:
            print(f"Search selected unknown task {task_id}")
            return

        # Unfold collapsed ancestors so the task isn't folded away.
        self._unfold_ancestors(task)

        # If the task itself is stashed and hidden, switch to show-all so it shows.
        if task.is_stashed and not self.show_all_mode:
            self.show_all_mode = True
            self.overlay.show_all = True

        # Rebuild so section-header state, stash visibility, and widgets are all
        # consistent, then focus the (now-visible) task.
        self.overlay.rebuild_widgets()
        visible = self.overlay._visible_tasks()
        idx = next((i for i, t in enumerate(visible) if t.id == task_id), None)
        if idx is not None:
            self.overlay.focused_index = idx
        self.overlay.update_display()
        save_active_tasks(self.tasks)

        # Restore focus to the app the user was in before searching.
        if self.previous_app:
            self.previous_app.activateWithOptions_(1)
            self.previous_app = None

    def _on_search_create(self, name: str):
        """Create a new task from the search box when nothing matched.

        Opens the New Task dialog pre-filled with the typed name, as a top-level
        task (parent context suppressed).
        """
        name = name.strip()
        if not name:
            return
        print(f"Search: creating new task '{name}'")
        # Pre-fill the dialog with the typed name (default time/ambitious).
        self._pending_prefill = {
            "name": name,
            "minutes": DEFAULT_TASK_MINUTES,
            "ambitious_minutes": 0,
        }
        self.new_task(suppress_parent=True)

    def edit_task(self):
        """Edit the focused task in place (⌃⌥⌘E): name, estimate, ambitious, parent, also-under.

        Its time on the clock is not editable here (that's ⌃⌥⌘+ / ⌃⌥⌘−). Edits
        whichever task is focused. If the dialog is already open, do nothing so
        re-pressing the hotkey (which the local monitor also delivers) doesn't
        reset the form.
        """
        if self.edit_dialog.isVisible():
            return
        task = self.overlay.get_focused_task()
        if not task:
            print("No task focused to edit")
            return
        self.previous_app = NSWorkspace.sharedWorkspace().frontmostApplication()
        self._editing_task_id = task.id

        by_id = {t.id: t for t in self.tasks}
        own_subtree = subtree_ids(self.tasks, root=task)
        parent = by_id.get(task.parent_task_id) if task.parent_task_id else None
        # 0 is the form's "no estimate"; a real estimate is kept inside the form's range.
        minutes = (max(MIN_TASK_MINUTES, min(MAX_TASK_MINUTES, round(task.estimated_seconds / 60)))
                   if task.has_estimate else 0)
        ambitious = round(task.ambitious_seconds / 60) if task.ambitious_seconds else 0
        self._edit_prefill_minutes = (minutes, ambitious)

        self.edit_dialog.reset()
        self.edit_dialog.set_available_parents(
            [(t.name, t.id) for t in self.tasks if t.id not in own_subtree],
            excluded_names=frozenset(t.name for t in self.tasks if t.id in own_subtree),
        )
        self.edit_dialog.set_parent_context(
            parent_name=parent.name if parent else "",
            parent_task_id=parent.id if parent else "",
        )
        self.edit_dialog.prefill(name=task.name, minutes=minutes, ambitious_minutes=ambitious,
                                 also=self._also_under_text(task))
        print(f"Editing task: {task.name}")
        self.edit_dialog.show()
        self.edit_dialog.raise_()
        self.edit_dialog.activateWindow()
        self.edit_dialog.name_input.setFocus()

    def _also_under_text(self, task: Task) -> str:
        """``task.also_under`` as the comma-separated names the dialog shows.

        An id that no longer names an active task (its category was completed)
        is kept as the raw id, so saving the form unchanged fails loudly rather
        than quietly dropping it.
        """
        names = {t.id: t.name for t in self.tasks}
        return ", ".join(names.get(tid, tid) for tid in task.also_under)

    def _on_task_edited(self, name: str, minutes: int, ambitious_minutes: int,
                        parent_task_id: str, also_under: Optional[list[str]] = None):
        """Apply a submitted edit to the task that was being edited."""
        task_id = self._editing_task_id
        self._editing_task_id = None
        task = next((t for t in self.tasks if t.id == task_id), None)
        if task is None:
            print(f"Edit target {task_id} no longer exists")
            return

        # Plan the re-file first, so a move that can't happen leaves the task
        # wholly untouched and the form comes back with the reason on it.
        new_parent_id = parent_task_id or None
        move = None
        if new_parent_id != task.parent_task_id:
            new_parent = next((t for t in self.tasks if t.id == new_parent_id), None)
            try:
                move = plan_move(self.tasks, task=task, new_parent=new_parent)
            except ValueError as exc:
                print(f"ERROR: not re-filing '{task.name}': {exc}")
                self._editing_task_id = task_id
                self.edit_dialog.error_label.setText(f"Can't move it: {exc}")
                self.edit_dialog.error_label.setVisible(True)
                self.edit_dialog.show()
                self.edit_dialog.raise_()
                self.edit_dialog.activateWindow()
                return

        if name != task.name:
            print(f"Renamed '{task.name}' -> '{name}'")
            task.name = name

        prefill_minutes, prefill_ambitious = self._edit_prefill_minutes
        if minutes != prefill_minutes:
            task.estimated_seconds = minutes * 60
            print(f"Estimate of '{task.name}' -> {f'{minutes} min' if minutes else 'none'}")
            # Same rule as the time-adjust path: sit at the level already reached,
            # so a lowered estimate doesn't alarm on the spot and a raised one re-arms.
            # (Taking the estimate off altogether lands on 0: nothing left to reach.)
            task.last_alarm_level = task.overtime_level()
            if not task.has_estimate and task.id in self.active_alarms:
                self.active_alarms.discard(task.id)
                if len(self.active_alarms) == 0:
                    stop_alarm()
        if ambitious_minutes != prefill_ambitious:
            task.ambitious_seconds = ambitious_minutes * 60 if ambitious_minutes > 0 else None
            print(f"Ambitious of '{task.name}' -> {ambitious_minutes or 'none'} min")
        also_under = list(also_under or [])
        if also_under != task.also_under:
            task.also_under = also_under
            print(f"'{task.name}' also under {also_under or 'nothing'}")

        reordered = move is not None
        if move is not None:
            # In place: the overlay holds this same list.
            self.tasks[:] = apply_move(self.tasks, move=move)
            self._unfold_ancestors(task)
            target = move.new_parent.name if move.new_parent else "top level"
            print(f"Moved '{task.name}' under {target}")

        save_active_tasks(self.tasks)
        if reordered:
            # Keep focus on the edited task: focused_index is a position in the
            # visible list, and the move just shifted what sits where.
            visible = self.overlay._visible_tasks()
            self.overlay.focused_index = next(
                (i for i, t in enumerate(visible) if t.id == task.id), self.overlay.focused_index)
            self.overlay.rebuild_widgets()
        self.overlay.update_display()

        # Restore focus to the app the user was in before editing.
        if self.previous_app:
            self.previous_app.activateWithOptions_(1)
            self.previous_app = None

    def add_time(self):
        """Add elapsed minutes to the focused task, backdated to now (⌃⌥⌘+).

        Opens the time-adjust dialog on the focused task (normally the running
        one). The entered minutes are attributed to the [now - N, now] window so
        they show up in the dashboard's time-of-day view just before now.
        """
        self._open_time_adjust(adding=True)

    def subtract_time(self):
        """Remove elapsed minutes from the focused task (⌃⌥⌘−).

        Trims the entered minutes off the most recent end of the task's timeline,
        capped at the time actually spent (elapsed never goes negative).
        """
        self._open_time_adjust(adding=False)

    def _open_time_adjust(self, adding: bool):
        """Shared opener for the add/remove-time dialog."""
        if self.time_adjust_dialog.isVisible():
            return
        task = self.overlay.get_focused_task()
        if not task:
            print(f"No task focused to {'add time to' if adding else 'remove time from'}")
            return
        self.previous_app = NSWorkspace.sharedWorkspace().frontmostApplication()
        self._time_adjust_task_id = task.id
        print(f"{'Adding time to' if adding else 'Removing time from'} task: {task.name}")
        self.time_adjust_dialog.open_for(task.name, adding)

    def _on_time_adjust_submitted(self, minutes: int, adding: bool):
        """Apply an add/remove-time submission to the task that was being edited."""
        task_id = self._time_adjust_task_id
        self._time_adjust_task_id = None
        task = next((t for t in self.tasks if t.id == task_id), None)
        if task is None:
            print(f"Time-adjust target {task_id} no longer exists")
            return

        # Snapshot for undo: a full intervals copy plus the scalars we touch.
        prev_intervals = [dict(iv) for iv in task.work_intervals]
        prev_elapsed = task.elapsed_seconds
        prev_alarm = task.last_alarm_level

        if adding:
            task.add_manual_minutes(minutes)
            print(f"Added {minutes} min to '{task.name}' (now {task.elapsed_seconds / 60:.1f} min)")
        else:
            removed = task.subtract_manual_minutes(minutes)
            removed_min = removed / 60
            if removed < minutes * 60 - 1:
                # Capped at the time actually spent — say so (never silently do less).
                print(f"Removed {removed_min:.1f} min from '{task.name}' "
                      f"(capped at time spent; now {task.elapsed_seconds / 60:.1f} min)")
            else:
                print(f"Removed {minutes} min from '{task.name}' (now {task.elapsed_seconds / 60:.1f} min)")

        # Re-derive the alarm level from the new elapsed. Adding past work should
        # not nag immediately; removing should re-arm a crossed alarm. check_alarm
        # fires on int(ratio) > last_alarm_level, so:
        if task.has_estimate:
            new_level = task.overtime_level()
            if adding:
                task.last_alarm_level = max(prev_alarm, new_level)   # suppress an immediate re-alarm
            else:
                task.last_alarm_level = min(prev_alarm, new_level)   # allow a future re-crossing to alarm
        else:
            task.last_alarm_level = 0

        self.undo_stack.append(UndoAction(
            kind="adjust_time",
            task=task,
            prev_work_intervals=prev_intervals,
            prev_last_alarm_level=prev_alarm,
            prev_elapsed_seconds=prev_elapsed,
        ))

        save_active_tasks(self.tasks)
        self.overlay.update_display()

        # Restore focus to the app the user was in before adjusting time.
        if self.previous_app:
            self.previous_app.activateWithOptions_(1)
            self.previous_app = None

    def show_help(self):
        """Toggle the hotkey help dialog."""
        if self.help_dialog.isVisible():
            self.help_dialog.hide()
        else:
            self.help_dialog.show()
            self.help_dialog.raise_()
            self.help_dialog.activateWindow()


def name_the_app() -> None:
    """Have macOS call this process "etime" -- in the Dock, the app switcher and
    the menu bar -- instead of "Python".

    The name comes from the running bundle, which is the Python launcher's, so
    its in-memory copy is renamed. This has to happen before the QApplication
    exists: that is when the process introduces itself to the Dock.
    """
    bundle = NSBundle.mainBundle()
    info = bundle.localizedInfoDictionary() or bundle.infoDictionary()
    if info is None:
        print("ERROR: no bundle info to rename -- the Dock will say 'Python'")
        return
    info["CFBundleName"] = "etime"


def main():
    """Main entry point."""
    name_the_app()
    app = QApplication(sys.argv)
    app.setApplicationName("etime")

    # CRITICAL FIX: Prevent Qt from exiting when all windows close
    # Tool windows don't count as "windows" for Qt, so when dialog closes,
    # Qt thinks there are no windows left and exits automatically
    app.setQuitOnLastWindowClosed(False)

    # Add exit handler
    def on_exit():
        print("Application exiting normally")

    app.aboutToQuit.connect(on_exit)

    try:
        # Create and run controller
        controller = AppController()

        # Run event loop
        exit_code = app.exec()
        print(f"Application exited with code: {exit_code}")
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("Application interrupted by user (Ctrl+C)")
        sys.exit(0)
    except Exception as e:
        print(f"Application crashed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
