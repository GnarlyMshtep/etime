"""New task dialog for etime application -- and, in edit mode, the edit dialog (⌃⌥⌘E)."""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QSpinBox, QWidget
)
from PyQt6.QtCore import Qt, pyqtSignal
from typing import Optional
from datetime import datetime
from PyQt6.QtGui import QFont, QKeyEvent, QValidator

from time_range import parse_time_range

from config import (
    DEFAULT_TASK_MINUTES, MIN_TASK_MINUTES, MAX_TASK_MINUTES,
    FONT_SIZE, FONT_FAMILY_SERIF
)


NO_ESTIMATE_TEXT = "no estimate"


class EstimateSpinBox(QSpinBox):
    """Minutes for the estimate, where 0 -- or an emptied field -- means none.

    A task with no estimate is an open-ended one (see ``Task.has_estimate``):
    it counts up and is never held against a number. Clearing the field is the
    natural way to say that, but a stock QSpinBox treats empty text as a typo
    and puts the old value back, so empty is read as 0 here.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setMinimum(0)
        self.setMaximum(MAX_TASK_MINUTES)
        self.setSuffix(" min")
        # Shown in place of "0 min".
        self.setSpecialValueText(NO_ESTIMATE_TEXT)

    def _is_blank(self, text: str) -> bool:
        return text.replace(self.suffix().strip(), "").strip() == ""

    def validate(self, text: str, pos: int):
        if self._is_blank(text):
            return (QValidator.State.Acceptable, text, pos)
        return super().validate(text, pos)

    def valueFromText(self, text: str) -> int:
        if self._is_blank(text):
            return 0
        return super().valueFromText(text)


class TaskDialog(QDialog):
    """Dialog for creating a new task, or (``edit_mode``) editing an existing one.

    Edit mode is the same form minus the When field: a task's time on the clock
    is never edited here, only what it's called, what it's estimated at, and
    where it's filed.
    """

    # Signal emitted when task is submitted
    # (name, minutes, ambitious_minutes, parent_task_id, start_iso, end_iso, also_under)
    # ambitious_minutes = 0 means None (no ambitious target)
    # parent_task_id = "" means no parent (top-level task)
    # start_iso/end_iso = "" means a live task that starts now; otherwise the task
    # is created already paused with that stretch of work already on the clock.
    # also_under = ids of further tasks it also counts under (see Task.also_under).
    task_submitted = pyqtSignal(str, int, int, str, str, str, list)

    # Edit mode only: (name, minutes, ambitious_minutes, parent_task_id, also_under),
    # with the same 0 / "" conventions as task_submitted.
    task_edited = pyqtSignal(str, int, int, str, list)

    def __init__(self, parent=None, edit_mode: bool = False):
        super().__init__(parent)
        self._edit_mode = edit_mode
        # Edit mode: names of the task being edited and its descendants, which
        # can't become its parent (that would be a cycle).
        self._excluded_parent_names: set[str] = set()
        self._setup_window()
        self._setup_ui()

    def _setup_window(self):
        """Configure dialog properties."""
        self.setWindowTitle("Edit Task" if self._edit_mode else "New Task")
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Dialog
        )

        # Styling — warm cream palette matching the overlay
        self.setStyleSheet("""
            QDialog {
                background-color: #F4EFE6;
                border: 2px solid #B89B72;
                border-radius: 12px;
            }
            QLabel {
                color: #2E2A24;
            }
            QLineEdit, QSpinBox {
                background-color: #FCFAF5;
                border: 1px solid #D6CCB8;
                border-radius: 6px;
                padding: 6px;
                font-size: 14px;
                color: #2E2A24;
            }
            QLineEdit:focus, QSpinBox:focus {
                border: 2px solid #B89B72;
            }
        """)

        self.setFixedWidth(350)

    def _setup_ui(self):
        """Setup UI elements."""
        layout = QVBoxLayout()
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        # Title
        title = QLabel("Edit Task" if self._edit_mode else "New Task")
        title_font = QFont(FONT_FAMILY_SERIF)
        title_font.setPointSize(17)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        # Name field
        name_layout = QHBoxLayout()
        name_label = QLabel("Name:")
        name_label.setFixedWidth(80)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g., paper-exp")
        name_layout.addWidget(name_label)
        name_layout.addWidget(self.name_input)
        layout.addLayout(name_layout)

        # When field — blank means "starting now", which is the usual case.
        # Filling it in backdates the task instead of starting a timer.
        when_layout = QHBoxLayout()
        when_label = QLabel("When:")
        when_label.setFixedWidth(80)
        self.when_input = QLineEdit()
        self.when_input.setPlaceholderText("now  —  or 2:30-4, 9/26 9-10:30")
        self.when_input.textChanged.connect(self._on_when_changed)
        when_layout.addWidget(when_label)
        when_layout.addWidget(self.when_input)
        when_container = QWidget()
        when_container.setLayout(when_layout)
        when_container.setVisible(not self._edit_mode)
        layout.addWidget(when_container)

        # Echoes back how the When text was actually read, because "2:30-4" involves
        # guessing which 2:30 you meant. Seeing it beats trusting it.
        self.when_preview = QLabel("")
        self.when_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.when_preview.setStyleSheet("color: #4F7A55; font-size: 11px;")
        self.when_preview.setVisible(False)
        layout.addWidget(self.when_preview)

        # Time field
        time_layout = QHBoxLayout()
        time_label = QLabel("Time:")
        time_label.setFixedWidth(80)
        self.time_input = EstimateSpinBox()
        self.time_input.setValue(DEFAULT_TASK_MINUTES)
        self.time_input.valueChanged.connect(lambda _: setattr(self, "_estimate_touched", True))
        time_layout.addWidget(time_label)
        time_layout.addWidget(self.time_input)
        layout.addLayout(time_layout)

        # Ambitious time field (QLineEdit so user can leave empty = no target)
        ambitious_layout = QHBoxLayout()
        ambitious_label = QLabel("Ambitious:")
        ambitious_label.setFixedWidth(80)
        self.ambitious_input = QLineEdit()
        self.ambitious_input.setPlaceholderText("optional mins")
        ambitious_layout.addWidget(ambitious_label)
        ambitious_layout.addWidget(self.ambitious_input)
        layout.addLayout(ambitious_layout)

        # Subtask parent field (hidden when no parent context)
        self.parent_layout = QHBoxLayout()
        self.parent_label = QLabel("Parent:")
        self.parent_label.setFixedWidth(80)
        self.parent_input = QLineEdit()
        self.parent_input.setPlaceholderText("none")
        self.parent_layout.addWidget(self.parent_label)
        self.parent_layout.addWidget(self.parent_input)
        self.parent_container = QWidget()
        self.parent_container.setLayout(self.parent_layout)
        self.parent_container.setVisible(False)
        self._parent_task_id = ""
        self._parent_name = ""  # Name pre-filled for the context parent
        self._when_range = None      # parsed When field, or None for "starting now"
        self._estimate_touched = False  # True once you've set the estimate by hand
        # (name, id) of every active task, so a manually-typed parent resolves.
        self._available_parents: list[tuple[str, str]] = []
        layout.addWidget(self.parent_container)

        # Further categories it counts under, besides its parent: "metagrad" on a
        # meeting filed under meetings. Comma-separated names of active tasks.
        also_layout = QHBoxLayout()
        also_label = QLabel("Also under:")
        also_label.setFixedWidth(80)
        self.also_input = QLineEdit()
        self.also_input.setPlaceholderText("optional  —  exact names, e.g. meetings, CASI")
        also_layout.addWidget(also_label)
        also_layout.addWidget(self.also_input)
        layout.addLayout(also_layout)

        # Error label (hidden by default)
        self.error_label = QLabel("")
        self.error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error_label.setStyleSheet("color: #D32F2F; font-size: 12px;")
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        # Instruction label
        instruction = QLabel(("Enter to save  |  Esc to cancel  |  blank parent = top level"
                              if self._edit_mode else
                              "Enter to start  |  When = backdate it, paused")
                             + "\nTime 0 or blank = open-ended: no estimate, no chime")
        instruction.setAlignment(Qt.AlignmentFlag.AlignCenter)
        instruction.setStyleSheet("color: #666666; font-size: 11px;")
        layout.addWidget(instruction)

        self.setLayout(layout)

    def _on_when_changed(self, text: str) -> None:
        """Show how the When text parsed, and size the estimate to match."""
        if not text.strip():
            self.when_preview.setVisible(False)
            self._when_range = None
            return
        try:
            block = parse_time_range(text)
        except ValueError as exc:
            self.when_preview.setText(str(exc))
            self.when_preview.setStyleSheet("color: #B23A2E; font-size: 11px;")
            self.when_preview.setVisible(True)
            self._when_range = None
            return

        self._when_range = block
        note = "  — that's in the future" if block.end > datetime.now() else ""
        self.when_preview.setText(block.describe() + note)
        self.when_preview.setStyleSheet(
            f"color: {'#B89B72' if note else '#4F7A55'}; font-size: 11px;")
        self.when_preview.setVisible(True)

        # Size the estimate to the block unless you've already set one yourself.
        # A backfilled meeting isn't an estimate you missed, so the default
        # shouldn't make it look like one.
        if not self._estimate_touched:
            clamped = max(MIN_TASK_MINUTES, min(MAX_TASK_MINUTES, block.minutes))
            self.time_input.blockSignals(True)
            self.time_input.setValue(clamped)
            self.time_input.blockSignals(False)

    def keyPressEvent(self, event: QKeyEvent):
        """Handle keyboard events."""
        key = event.key()

        if key == Qt.Key.Key_Return or key == Qt.Key.Key_Enter:
            # Submit the task
            self._submit()
        elif key == Qt.Key.Key_Escape:
            # Cancel
            self.reject()
        else:
            # Default handling
            super().keyPressEvent(event)

    def showEvent(self, event):
        """Called when dialog is shown."""
        super().showEvent(event)

        # Center on screen
        screen = self.screen().availableGeometry()
        x = (screen.width() - self.width()) // 2
        y = (screen.height() - self.height()) // 2
        self.move(x, y)

        # Focus on name input
        self.name_input.setFocus()
        self.name_input.selectAll()

    def _submit(self):
        """Submit the task."""
        name = self.name_input.text().strip()

        if not name:
            print("Empty task name, not submitting")
            return

        minutes = self.time_input.value()

        # 0 = no estimate: an open-ended task that just counts up.
        if minutes < 0:
            print("ERROR: Timer length can't be negative")
            return

        # Parse ambitious time (empty string = None/0)
        ambitious_text = self.ambitious_input.text().strip()
        if ambitious_text == "":
            ambitious_minutes = 0
        else:
            try:
                ambitious_minutes = int(ambitious_text)
            except ValueError:
                self.error_label.setText("Ambitious time must be a number")
                self.error_label.setVisible(True)
                print(f"ERROR: Invalid ambitious time: '{ambitious_text}'")
                return

            if ambitious_minutes < 0:
                self.error_label.setText("Ambitious time must be positive")
                self.error_label.setVisible(True)
                return

        # A stretch target is a tighter version of the estimate, so without an
        # estimate there is nothing for it to be a tighter version of.
        if ambitious_minutes > 0 and minutes == 0:
            self.error_label.setText("An ambitious time needs an estimate")
            self.error_label.setVisible(True)
            print(f"ERROR: Ambitious ({ambitious_minutes}m) with no estimate")
            return

        # Validate ambitious <= estimated (when ambitious is set)
        if ambitious_minutes > 0 and ambitious_minutes > minutes:
            self.error_label.setText("Ambitious time must be <= estimated time")
            self.error_label.setVisible(True)
            print(f"ERROR: Ambitious ({ambitious_minutes}m) > estimated ({minutes}m)")
            return

        self.error_label.setVisible(False)

        # Determine parent task ID. An empty field = top-level task. If the text
        # is unchanged from the pre-filled context parent, use that id directly;
        # otherwise resolve the typed name against the active task list.
        parent_text = self.parent_input.text().strip()
        if not parent_text:
            parent_id = ""
        elif parent_text == self._parent_name and self._parent_task_id:
            parent_id = self._parent_task_id
        else:
            parent_id = self._resolve_task_name(parent_text)
            if parent_id is None:
                return

        also_under: list[str] = []
        for also_text in (a.strip() for a in self.also_input.text().split(",")):
            if not also_text:
                continue
            also_id = self._resolve_task_name(also_text)
            if also_id is None:
                return
            if also_id == parent_id:
                self._show_error(f"It's already filed under '{also_text}'")
                return
            if also_id not in also_under:
                also_under.append(also_id)

        if self._edit_mode:
            print(f"TaskDialog (edit) submitting: name='{name}', minutes={minutes}, "
                  f"ambitious={ambitious_minutes}, parent={parent_id or 'none'}, "
                  f"also_under={also_under}")
            # Close first, then emit: if the edit can't be applied, the handler
            # reopens this form with the reason, and that must not be undone here.
            self.accept()
            self.task_edited.emit(name, minutes, ambitious_minutes, parent_id, also_under)
            return

        # Re-parse rather than trusting the cached value: the preview could be
        # stale if the text changed without the signal landing.
        try:
            block = parse_time_range(self.when_input.text())
        except ValueError as exc:
            self.error_label.setText(str(exc))
            self.error_label.setVisible(True)
            return
        start_iso = block.start.isoformat() if block else ""
        end_iso = block.end.isoformat() if block else ""

        when_str = f", when={block.describe()}" if block else ""
        print(f"TaskDialog submitting: name='{name}', minutes={minutes}, "
              f"ambitious={ambitious_minutes}, parent={parent_id or 'none'}{when_str}, "
              f"also_under={also_under}")

        # Emit signal (ambitious_minutes=0 means None, parent_id="" means top-level,
        # empty start/end means start it now)
        self.task_submitted.emit(name, minutes, ambitious_minutes, parent_id,
                                 start_iso, end_iso, also_under)

        # Close dialog
        self.accept()
        print("TaskDialog closed")

    def _show_error(self, text: str) -> None:
        self.error_label.setText(text)
        self.error_label.setVisible(True)
        print(f"ERROR: {text}")

    def _resolve_task_name(self, text: str) -> Optional[str]:
        """Id of the one active task named ``text``, or None after showing why not.

        Shared by the Parent and Also-under fields, which name tasks the same way.
        """
        matches = [
            tid for (nm, tid) in self._available_parents
            if nm.strip().lower() == text.lower()
        ]
        if not matches and text.lower() in self._excluded_parent_names:
            self._show_error("Can't file a task under itself or its own subtask")
            return None
        if len(matches) == 0:
            self._show_error(f"No active task named '{text}'")
            return None
        if len(matches) > 1:
            self._show_error(f"'{text}' matches multiple tasks")
            return None
        return matches[0]

    def set_parent_context(self, parent_name: str, parent_task_id: str) -> None:
        """Set the parent task context for the subtask field."""
        self._parent_task_id = parent_task_id
        self._parent_name = parent_name or ""
        if parent_name and parent_task_id:
            self.parent_input.setText(parent_name)
            self.parent_container.setVisible(True)
        else:
            # Edit mode always shows the field: it's how a top-level task gets filed.
            self.parent_container.setVisible(self._edit_mode)
            self._parent_task_id = ""
            self._parent_name = ""

    def set_available_parents(self, parents: list[tuple[str, str]],
                              excluded_names: frozenset[str] = frozenset()) -> None:
        """Provide (name, id) of active tasks so a typed parent name resolves.

        ``excluded_names`` (edit mode) are tasks that may not become the parent,
        named so the error can say why rather than "no task named ...".
        """
        self._available_parents = parents
        self._excluded_parent_names = {n.strip().lower() for n in excluded_names}

    def prefill(self, name: str, minutes: int, ambitious_minutes: int, when: str = "",
                also: str = "") -> None:
        """Pre-fill the fields (e.g. to restore text after undoing a creation)."""
        self.name_input.setText(name)
        self.time_input.setValue(minutes)
        self.ambitious_input.setText(str(ambitious_minutes) if ambitious_minutes > 0 else "")
        self.when_input.setText(when)
        self.also_input.setText(also)

    def reset(self):
        """Reset dialog to default state."""
        self.name_input.clear()
        self.time_input.setValue(DEFAULT_TASK_MINUTES)
        self.ambitious_input.clear()
        self.when_input.clear()
        self.when_preview.setVisible(False)
        self._when_range = None
        self._estimate_touched = False
        self.error_label.setVisible(False)
        self.parent_input.clear()
        self.also_input.clear()
        self.parent_container.setVisible(False)
        self._parent_task_id = ""
        self._parent_name = ""
        self._available_parents = []
        self._excluded_parent_names = set()
