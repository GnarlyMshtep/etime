# etime (Evolved Timer)

A macOS floating overlay timer app for productivity tracking. Track time spent on concurrent tasks with estimated vs actual time tracking.

## Features

- **Floating overlay window** - Always on top at top-right, shows all active tasks
- **Global hotkeys** - Control everything without switching windows
- **Auto-start tasks** - New tasks start immediately
- **Ambitious time targets** - Optional stretch goals with green visual state and confetti on completion
- **Open-ended tasks** - Leave the estimate off (Time 0 or blank) and a task just counts up: no overtime, no chime, no accuracy score
- **A chirp at the estimate** - One bird chirp when a task reaches its estimate, one quiet ping each further time it goes by. Nothing loops, nothing needs dismissing
- **Past-the-estimate cue** - Sienna text once elapsed ≥ estimate; bold until you acknowledge it (⌃⌥⌘Q, pause or complete)
- **Chill footer** - A small pixelated portrait at the bottom of the overlay with a line about not over-optimizing yourself
- **Satisfying completion** - Confetti for all completions; green flash + extra confetti for ambitious
- **Focus restoration** - Returns focus to your previous app after creating tasks
- **Minimize/show overlay** - Hide the window when you need focus
- **Persistent storage** - Tasks saved to ~/.etime/
- **Task history** - Completed tasks logged to history.jsonl
- **Custom sounds** - Use your own .aiff files for the chime, the nudge, success, and ambitious completions
- **Subtasks** - Create subtasks nested under parent tasks (cosmetic grouping with independent timers)
- **Work intervals** - Precise time tracking records when work actually happens (pause/resume timestamps)
- **Sleep detection** - Auto-pauses all tasks when Mac sleeps, resumes on wake
- **Task stash** - Hide paused tasks from the overlay without completing them; reveal with "show all" toggle
- **Help menu** - Toggle hotkey reference with ⌃⌥⌘H
- **Web dashboard** - Daily review with date picker, interval-based timeline, and sortable task table

## Installation

### Requirements
- macOS (tested on Sonoma/Sequoia)
- Python 3.11+
- Accessibility permissions (for global hotkeys)

### Setup

1. Clone or download this repository
2. Install dependencies:
   ```bash
   cd ~/Dev/etime
   pip install -r requirements.txt
   ```

3. Run the app:
   ```bash
   python main.py
   ```

4. **Grant Accessibility permissions**:
   - Go to System Settings → Privacy & Security → Accessibility
   - Enable etime (or Terminal/Python if running from terminal)
   - Restart the app if needed

## Usage

### Global Hotkeys

All hotkeys use: **Control (⌃) + Option (⌥) + Command (⌘)**

| Hotkey | Action |
|--------|--------|
| ⌃⌥⌘N | **New** task - Opens dialog to create and auto-start a task |
| ⌃⌥⌘P | **Toggle** start/pause - Switch between running and paused |
| ⌃⌥⌘C | **Complete** focused task (moves to history) |
| ⌃⌥⌘E | **Edit** focused task - name, estimate, ambitious, parent (blank = top level), also under. Never its time on the clock |
| ⌃⌥⌘↑ | Move focus **up** |
| ⌃⌥⌘↓ | Move focus **down** |
| ⌃⌥⌘Q | **Quiet** - Acknowledge chimes: un-bolds the tasks, cuts off a sound still playing |
| ⌃⌥⌘U | **Undo** - Restore last completed task (single-level) |
| ⌃⌥⌘S | **Shrink** - Hide/show the overlay window |
| ⌃⌥⌘H | **Help** - Toggle hotkey reference popup |
| ⌃⌥⌘T | **Toggle subtask** - Make focused task a subtask of the task above it |
| ⌃⌥⌘A | **All** - Toggle show all (reveals stashed tasks) |
| ⇧⌃⌥⌘→ | **Stash** - Hide focused task (must be paused) |
| ⇧⌃⌥⌘← | **Unstash** - Restore focused task (in show-all mode) |

### Subtasks

Subtasks provide a cosmetic parent-child grouping. Each subtask has its own independent timer.

**Creating a subtask via dialog:**
1. Focus the intended parent task (⌃⌥⌘↑/↓)
2. Press ⌃⌥⌘N to open the new task dialog
3. The "Parent:" field shows the focused task's name
4. Leave it filled to create a subtask, or clear it for a top-level task
5. Subtask appears indented right below its parent

**Toggling subtask status on existing tasks:**
- Focus a task and press ⌃⌥⌘T to make it a subtask of the task above
- Press ⌃⌥⌘T again to un-subtask it

**Behavior:**
- Subtasks show indented in the overlay when their parent is active
- Completing a parent does not affect subtasks — they remain active but lose their indent
- Double-nesting (subtask of a subtask) works at the data level but only shows single indent in the overlay

### Task Stash

Stashing hides paused tasks from the overlay without completing or deleting them. Useful when the overlay gets cluttered with many tasks.

- **Stash** (⇧⌃⌥⌘→): Hides the focused task. Only paused tasks can be stashed — pause first with ⌃⌥⌘P.
- **Show all** (⌃⌥⌘A): Toggles visibility of stashed tasks. An "All" label appears at the top-left when active. Stashed tasks appear dimmed with a ⏸ prefix.
- **Unstash** (⇧⌃⌥⌘←): Restores a stashed task to the normal view. Only works in show-all mode.
- Stashed state persists across restarts.
- Focus navigation skips stashed tasks in the normal view.
- In show-all mode, stashing/unstashing updates the marker in-place (no animation).

### Work Intervals

etime tracks precise work intervals — every start/resume and pause/complete records a timestamp pair. This means:

- **Elapsed time is computed from actual work intervals**, not from a running counter
- **Dashboard timeline** shows when work actually happened, not just when tasks were completed
- **Pause/resume** creates clean interval boundaries
- **Sleep/wake** automatically closes and opens intervals

Old tasks without interval data display correctly using their stored `elapsed_seconds`.

### Task States & Colors

- **Focused task**: Light blue background with ► indicator
- **Ongoing (not focused)**: Dimmed gray text
- **Paused**: Gray text, shows elapsed time
- **Past its estimate**: Sienna text when elapsed ≥ estimated
- **Just chimed**: Bold text until acknowledged
- **Open-ended** (no estimate): shows only its own time, e.g. `47:12`, and never changes colour for running long

### Data Files

All data stored in `~/.etime/`:
- `active.json` - Current active tasks (auto-saved)
- `history.jsonl` - Completed tasks (append-only log)
- `chime.aiff` - Custom "reached the estimate" sound (optional, falls back to the bundled bird chirp, `assets/chirp.wav`)
- `alarm.aiff` - Custom nudge sound for 2x, 3x... (optional, falls back to system "Ping")

### Estimates, Chimes, and Open-Ended Tasks

An estimate is a guess, so reaching it is something to know about rather than something to be rung at.

- **At the estimate (1x)**: one bird chirp, and the footer says a word about it
- **Each further time it goes by (2x, 3x, ...)**: one quiet ping
- **Nothing loops.** There is nothing to dismiss; the task stays **bold** until you press ⌃⌥⌘Q, pause it or complete it
- **Once means once**: pausing and resuming a task, or the Mac sleeping and waking, doesn't sound it again
- **Volumes** are `CHIME_VOLUME` and `NUDGE_VOLUME` in `config.py`

**Open-ended tasks.** In the New Task dialog set Time to 0, or clear it, and the task has no estimate at all. It counts up, shows only its own time, never goes sienna, never chimes, and is left out of the dashboard's accuracy and calibration figures. Use it for exploring, reading, anything whose length you can't know. There is no separate "chill" switch: leaving the estimate off is the whole gesture. ⌃⌥⌘E adds or removes an estimate later. (To make open-ended the default for new tasks, set `DEFAULT_TASK_MINUTES = 0`.)

**The bird** is synthesised by `scripts/make_chirp.py` (edit the notes and re-run for a different one), or drop a recording at `~/.etime/chime.aiff`.

### The Chill Footer

The bottom of the overlay holds a small pixelated portrait and a line, which change every 20 minutes or when you click it.

```bash
.venv/bin/python scripts/make_chill_faces.py --from ~/path/to/photos --apply
```

cuts a face out of each photo (macOS's on-device face detector) into `assets/faces/`, which is committed with the repo. With no portraits the footer shows its lines alone and says so at startup. The lines live in `chill_buddy.py`; `CHILL_FACE_GRID` in `config.py` sets how chunky the pixels are, and `CHILL_BUDDY_ENABLED = False` turns the footer off.

## Ambitious Time

Ambitious time is an optional **stretch goal** for each task. It represents a slightly unrealistic "push yourself" target, separate from your realistic estimate.

### How It Works

- When creating a task (⌃⌥⌘N), set the "Ambitious" field (leave empty to skip)
- Ambitious time must be ≤ estimated time
- Time display shows 3 values: `actual / ambitious / estimated`
- If no ambitious time is set: `actual / --:-- / estimated`

### Visual States

- **Green text**: Task is ongoing and elapsed < ambitious time (you're on track!)
- **Normal text**: Task passed ambitious time but still within estimate
- **Red text**: Task exceeded estimate (overtime)

### Completion Celebration

- **Within ambitious time**: "Glass" sound + green flash + lots of confetti + fade out
- **Normal completion**: "Purr" sound + mini confetti + fade out
- Both auto-dismiss active alarms

### Customizing Sounds

**Alarm sound** (loops when overtime):
```bash
ffmpeg -i input.mp3 ~/.etime/alarm.aiff
```
Falls back to system "Ping" if no custom file.

**Success sound** (normal completion):
```bash
ffmpeg -i input.mp3 ~/.etime/success.aiff
```
Falls back to system "Purr" → "Hero".

**Ambitious sound** (completed within ambitious time):
```bash
ffmpeg -i fanfare.mp3 ~/.etime/ambitious.aiff
```
Falls back to system "Glass" → "Purr" → "Hero".

## Task Lifecycle Diagram

### State Machine

```
┌─────────┐
│ BACKLOG │ (Rare - tasks auto-start by default)
└────┬────┘
     │ start (opens work interval)
     ↓
┌─────────────────┐ ◄── resume (opens interval) ──┐
│ ONGOING         │                                │
│                 │                                │
│ [ambitious]     │                                │
│  elapsed < amb  │                                │
│  GREEN text     │                                │
│        │        │                                │
│        ↓        │                                │
│ [normal]        │                                │
│  amb ≤ elapsed  │                                │
│  < estimated    │                                │
│  BLACK text     │                                │
│        │        │                                │
│        ↓        │                                │
│ [overtime]      │                                │
│  elapsed ≥ est  │                                │
│  RED text       │                                │
└────┬────────────┘                                │
     │                                             │
     ├──→ pause (closes interval) ► ┌──────────────┤
     │    alarm silenced if active  │    PAUSED    │
     │                              │  GRAY text   │
     │                              └──────┬───────┘
     │                                     │
     │                              stash (⇧⌃⌥⌘→)
     │                                     ↓
     │                              ┌──────────────┐
     │                              │   STASHED    │
     │                              │  hidden from │
     │                              │  default view│
     │                              └──────┬───────┘
     │                                     │
     │                              unstash (⇧⌃⌥⌘←)
     │                              (in show-all mode)
     │                                     ↓
     │                              ┌──────────────┐
     │                              │  → PAUSED    │
     │                              └──────────────┘
     │
     └──→ complete (closes interval) ► ┌───────────────┐
                                       │   COMPLETED   │
                                       │               │
                                       │ if ambitious:  │
                                       │  Glass sound + │
                                       │  green flash + │
                                       │  confetti      │
                                       │ else:          │
                                       │  Purr sound +  │
                                       │  mini confetti │
                                       └───────┬───────┘
                                               │
                                               │ undo (⌃⌥⌘U)
                                               │ (opens new interval)
                                               ↓
                                       ┌───────────────┐
                                       │  → ONGOING    │
                                       │  removed from │
                                       │  history      │
                                       └───────────────┘

Sleep → auto-pauses all ONGOING tasks (closes intervals)
Wake  → auto-resumes those tasks (opens new intervals)
```

### Visual States & Colors

| State | Appearance | Trigger |
|-------|-----------|---------|
| **Ambitious (ongoing)** | Green text (#2E7D32) | elapsed < ambitious_seconds |
| **Focused + Ongoing** | Light blue bg, black text, ► indicator | Focus navigation, past ambitious |
| **Unfocused + Ongoing** | White bg, gray text (#666), space indicator | Not focused |
| **Paused** | Gray text (#999), shows elapsed time | ⌃⌥⌘P on ongoing task |
| **Overtime** | **Red text** (#D32F2F) | elapsed ≥ estimated |
| **Alarmed** | **Bold text** | Alarm triggers at 1x, 2x, 3x... |
| **Subtask** | Indented left margin | parent_task_id set, parent active |
| **Stashed (show-all)** | Dimmed gray bg, ⏸ prefix, gray text | is_stashed=True, show-all mode on |

### Alarm Lifecycle

```
Task running → Elapsed ≥ Estimated
                    ↓
              Alarm triggers at 1x, 2x, 3x...
                    ↓
         ┌──────────┴───────────┐
         │                      │
    Task bolded            Sound loops
         │                      │
         └──────────┬───────────┘
                    ↓
         ┌──────────┼───────────────┐
         │          │               │
   ⌃⌥⌘Q pressed  Task completed  Task paused
         │          │               │
         └──────────┴───────────────┘
                    ↓
              Alarm dismissed
         (sound stops, bold removed)
         Pause: alarm re-fires on resume
```

## Dashboard

etime includes a web dashboard for daily review, auto-launched when etime starts.

### Access

- **URL**: http://localhost:5173
- **Date picker**: Click the date in the header to view any day
- **URL param**: http://localhost:5173/?date=2026-01-15
- **Auto-refresh**: Every 60 seconds

### Features

- **Summary stats**: Tasks completed, total time, accuracy, distractions, ambitious goals hit
- **Time breakdown chart**: Horizontal bar chart showing elapsed vs estimated vs ambitious per task
- **Daily timeline**: Work minutes per hour based on actual work intervals (falls back to completion-hour for old tasks)
- **Task table**: Sortable columns, shows elapsed, % of day, ambitious, estimated, accuracy, status. Subtasks shown with ↳ prefix
- **Insights**: Calibration feedback, ambitious goal tracking, distraction timestamps
- **Active tasks**: Shows currently running tasks (live section)

### Historical Data

Use `etime-dash-day` to view a dashboard for a specific date:

```bash
./etime-dash-day 01/15/2026
```

Opens a dashboard on port 5174 filtered to that date.

### Distraction Tracking

The dashboard integrates distraction data from `~/Dev/DistractionCount/distraction_count.txt` (one timestamp per line in `YYYY-MM-DD HH:MM:SS` format).

## Building Standalone App

To create a standalone macOS application:

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name "etime" main.py
```

The app will be at `dist/etime.app` - you can drag it to Applications.

## Tips

- Create a new task with ⌃⌥⌘N, enter name and time, press Enter
- Use ⌃⌥⌘↑/↓ to navigate between tasks
- Use ⌃⌥⌘P to toggle between running and paused
- Use ⌃⌥⌘S to hide the overlay when you need screen space
- Use ⌃⌥⌘H to see all hotkeys at a glance
- Pause tasks when taking breaks (timer stops, can resume later)
- Complete tasks when done (saves to history, removes from overlay)
- When alarms trigger, they loop until you press ⌃⌥⌘Q or pause the task
- Tasks are saved automatically on every change
- Closing your Mac lid auto-pauses all tasks; opening resumes them

## Architecture

```
main.py           # Entry point, AppController, SleepObserver, HelpDialog
models.py         # Task dataclass, TaskState enum, work intervals
storage.py        # File I/O (active.json, history.jsonl)
config.py         # Constants and paths
timer_engine.py   # QTimer with alarm logic
sounds.py         # Alarm playback (NSSound)
overlay.py        # Main overlay window
task_dialog.py    # New task popup (with subtask parent field); also the ⌃⌥⌘E edit dialog
task_tree.py      # Moving a task + its subtree under a new parent (edit dialog, scripts)
hotkeys.py        # Quartz event tap for global hotkeys
dashboard/        # Flask web dashboard
  __init__.py     # Launcher (auto-start, PID management)
  server.py       # Flask app, API endpoints
  templates/      # HTML templates
etime-dash-day    # CLI tool for historical date dashboards
```

## Troubleshooting

### Hotkeys don't work
- Ensure Accessibility permissions are granted
- Check System Settings → Privacy & Security → Accessibility
- Restart the app after granting permissions
- **Hotkeys stop working after a while**: macOS can silently kill the Quartz event tap even though it reports as enabled. etime proactively recreates the tap every ~60 seconds to recover from this. If hotkeys still don't respond, restart the app. If the problem persists, try toggling the Accessibility permission off and back on.

### Alarm doesn't play
- Default alarm uses system "Ping" sound
- To use custom alarm, place `.aiff` file at `~/.etime/alarm.aiff`

### Window doesn't stay on top
- This should not happen - report as bug if it does
- Window has Qt.WindowStaysOnTopHint flag

## License

MIT

## Author

Built with Claude Code for productive PhD work.
