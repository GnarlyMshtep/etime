"""Timer engine with alarm checking for etime application."""

from typing import Optional, List
from PyQt6.QtCore import QTimer, QObject, pyqtSignal

from models import Task, TaskState
from config import TIMER_INTERVAL_MS, TIMER_INCREMENT_S


def check_alarm(task: Task) -> Optional[int]:
    """
    Check if task should trigger an alarm.

    Args:
        task: Task to check.

    Returns:
        Alarm level (1 for overtime, 2 for 2x, 3 for 3x, etc.) or None.
    """
    if task.state != TaskState.ONGOING:
        return None

    # 0 for a task under its estimate -- and for one with no estimate at all,
    # which therefore never gets here however long it runs.
    current_level = task.overtime_level()
    if current_level > task.last_alarm_level:
        return current_level

    return None


class TimerEngine(QObject):
    """Timer engine that updates task elapsed times and checks for alarms."""

    # Signals
    tick = pyqtSignal()  # Emitted on every timer tick
    alarm = pyqtSignal(str, int)  # Emitted when alarm triggers (task_id, level)
    ambitious_passed = pyqtSignal(str)  # Emitted once as a task's clock crosses its ambitious time (task_id)

    def __init__(self, tasks: List[Task]):
        """
        Initialize timer engine.

        Args:
            tasks: List of tasks to manage (reference, not copy).
        """
        super().__init__()
        self.tasks = tasks
        self.timer = QTimer()
        self.timer.timeout.connect(self._on_tick)
        self.timer.setInterval(TIMER_INTERVAL_MS)

    def start(self) -> None:
        """Start the timer."""
        self.timer.start()

    def stop(self) -> None:
        """Stop the timer."""
        self.timer.stop()

    def _on_tick(self) -> None:
        """Handle timer tick: update elapsed times and check alarms."""
        # Update elapsed time for all ONGOING tasks
        for task in self.tasks:
            if task.state == TaskState.ONGOING:
                before = task.elapsed_seconds
                task.elapsed_seconds = task.compute_elapsed()

                # The moment the clock crosses the ambitious time. Emitted ahead
                # of the alarm so that, when both land on one tick, the estimate
                # is the one that's seen.
                ambitious = task.ambitious_seconds
                if ambitious is not None and before < ambitious <= task.elapsed_seconds:
                    self.ambitious_passed.emit(task.id)

                # Check if alarm should trigger
                alarm_level = check_alarm(task)
                if alarm_level is not None:
                    # Update last alarm level
                    task.last_alarm_level = alarm_level
                    # Emit alarm signal
                    self.alarm.emit(task.id, alarm_level)

        # Emit tick signal for UI updates
        self.tick.emit()
