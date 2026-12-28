"""Configuration constants for etime application."""

from pathlib import Path

# Directories and files
ETIME_DIR = Path.home() / ".etime"
ACTIVE_FILE = ETIME_DIR / "active.json"
HISTORY_FILE = ETIME_DIR / "history.jsonl"
ALARM_FILE = ETIME_DIR / "alarm.aiff"
CHIME_FILE = ETIME_DIR / "chime.aiff"  # optional: your own sound for "reached the estimate"

# Things that ship with the app rather than living in ~/.etime.
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
BUNDLED_CHIME_FILE = ASSETS_DIR / "chirp.wav"  # the bird; made by scripts/make_chirp.py

# How loud the two estimate sounds play, 0-1 of system volume. Neither loops.
CHIME_VOLUME = 0.7   # the chirp when a task reaches its estimate
NUDGE_VOLUME = 0.35  # the ping each further time the estimate goes by (2x, 3x, ...)
SUCCESS_SOUND_FILE = ETIME_DIR / "success.aiff"

# Timer constants
TIMER_INTERVAL_MS = 100  # 100ms tick for smooth updates
TIMER_INCREMENT_S = 0.1  # 0.1 second increment per tick

# Window positioning
WINDOW_MARGIN_X = 10  # Small margin from edge
WINDOW_MARGIN_Y = 10  # Small margin from top

# Colors (hex codes) — "warm paper / study" palette to match the brown-on-grey
# clock favicon. Text colors keep their original semantic names.
COLOR_FOCUSED = "#EFE3C8"  # Warm parchment highlight behind the focused task
COLOR_OVERTIME = "#B5633C"  # Burnt-sienna text for tasks past their estimate (was brick red)
COLOR_OVERTIME_BG = "#F8ECE2"          # Pale clay fill for a folded section hiding one
COLOR_OVERTIME_BG_FOCUSED = "#F2DFD0"  # ...and when that section is focused
COLOR_PAUSED = "#A79E8E"  # Muted taupe text for paused tasks
COLOR_NORMAL = "#2E2A24"  # Near-black espresso text for normal tasks
COLOR_UNFOCUSED = "#8A8175"  # Soft stone text for non-focused ongoing tasks
COLOR_AMBITIOUS = "#4F7A55"  # Sage green text for tasks within ambitious time
COLOR_BACKGROUND = "#FFFFFF"  # White background

# Surfaces (window + task cards)
COLOR_WINDOW_BG = "#F4EFE6"      # Warm cream window backdrop
COLOR_WINDOW_BORDER = "#B89B72"  # Muted brown window border
COLOR_CARD_BG = "#FCFAF5"        # Off-white card
COLOR_CARD_BORDER = "#E4DBCA"    # Faint sand card border
COLOR_FOCUSED_BORDER = "#B89B72" # Brown border for the focused card
COLOR_RECENT = "#D9A441"         # Warm gold accent for recently-active tasks
COLOR_LAST_RUN_BG = "#D6D2CA"    # Warm grey fill for the last-run "return here" task
COLOR_WAITING = "#3F6493"        # Slate blue text for tasks blocked on something external
COLOR_WAITING_BG = "#DCE6F2"     # Pale blue fill behind a waiting task

# The last-run task must have run at least this long to be highlighted (a shorter
# run usually means you started it and immediately paused).
LAST_RUN_MIN_SECONDS = 3.0

# Roots estimated at exactly a minute are category tags, not real work: they hold
# no time of their own and act as the tag the dashboard totals under. Kept here
# rather than in main.py so scripts can share it without importing PyQt6.
CATEGORY_ESTIMATE_SECONDS = 60

# Sounds
AMBITIOUS_SOUND_FILE = ETIME_DIR / "ambitious.aiff"

# The chill footer: a small pixelated portrait at the bottom of the overlay with
# a line to take the edge off (chill_buddy.py). Portraits are cut by
# scripts/make_chill_faces.py into assets/faces/, which is committed.
CHILL_BUDDY_ENABLED = True
CHILL_FACES_DIR = ASSETS_DIR / "faces"
CHILL_FACE_GRID = 36       # pixels across the portrait: lower = chunkier
CHILL_FACE_DISPLAY = 72    # size it's drawn at, in points (keep it a multiple of the grid)
CHILL_ROTATE_MINUTES = 20  # a new face and line this often
COLOR_CHILL_TEXT = "#7A6F5E"  # Soft brown-grey for the footer's line

# Fonts
FONT_FAMILY_MONO = "Menlo"  # Monospace font for time display (fixes SF Mono warning)
FONT_FAMILY_SERIF = "Georgia"  # Fresh serif for task names / headers
FONT_SIZE = 14

# Focus indicator
FOCUS_INDICATOR = "►"  # U+25BA
NO_FOCUS_INDICATOR = " "

# Animation durations
FADE_IN_DURATION_MS = 300
FADE_OUT_DURATION_MS = 300

# Task defaults
DEFAULT_TASK_MINUTES = 15
MIN_TASK_MINUTES = 1
MAX_TASK_MINUTES = 999

# Dashboard
DASHBOARD_PORT = 5173
DASHBOARD_PID_FILE = ETIME_DIR / "dashboard.pid"
DISTRACTION_FILE = Path.home() / "Dev" / "DistractionCount" / "distraction_count.txt"
DETERRED_FILE = Path.home() / "Dev" / "DistractionCount" / "deterred_count.txt"

# Hotkey definitions (macOS virtual key codes)
KEY_N = 45    # N key - New task
KEY_P = 35    # P key - Toggle start/pause
KEY_C = 8     # C key - Complete task
KEY_Q = 12    # Q key - Dismiss alarm
KEY_S = 1     # S key - Minimize/show overlay
KEY_U = 32    # U key - Undo complete
KEY_H = 4     # H key - Help menu
KEY_T = 17    # T key - Toggle subtask
KEY_F = 3     # F key - Fold/unfold subtasks of focused task
KEY_UP = 126  # Up arrow - Focus up
KEY_DOWN = 125  # Down arrow - Focus down
KEY_A = 0       # A key - Toggle show all (stashed tasks)
KEY_LEFT = 123  # Left arrow - Unstash (with Shift)
KEY_RIGHT = 124 # Right arrow - Stash (with Shift)
KEY_G = 5       # G key - Log deterred distraction
KEY_SLASH = 44  # / key - Search tasks
KEY_E = 14      # E key - Edit focused task's name
KEY_W = 13      # W key - Mark/unmark the focused task as waiting on something external
KEY_EQUAL = 24  # = / + key - Add elapsed minutes to focused task
KEY_MINUS = 27  # - / _ key - Remove elapsed minutes from focused task
