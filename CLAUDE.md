# etime: notes for Claude

## Restart etime after changing it

Whenever you change etime's code or assets, restart the running app yourself so
the change is live. Matan has said this needs no asking (2026-12-29). Say in
your report that you restarted.

etime runs as `python main.py` in tmux session `etime`, pane `%0`, with the venv
active. To restart:

1. Find it: `pgrep -f "main.py"`.
2. Check it is safe (below). If it is not, wait and check again.
3. `kill -TERM <pid>`, confirm it is gone, then
   `tmux send-keys -t %0 "python main.py" Enter` (started from that pane it
   keeps its hotkey permissions).
4. Read the pane: it should say `Loaded N active tasks` with the same N as
   before, and show no traceback.

The dashboard is a separate process (`~/.etime/dashboard.pid`). Restart it only
when dashboard code changed: `dashboard.stop()` then `dashboard.launch()`.

### When a restart is safe

etime keeps its tasks in memory, writes `~/.etime/active.json` after every
action, reads it only at startup, and does **not** save on quit. So:

- The last lines of the pane must show a finished action (`Task saved
  successfully`, `TaskDialog closed`, ...), not a dialog still open. Killing it
  mid-dialog loses what was being typed.
- Never restart when the file on disk could be older than the app's memory.
- Copy `~/.etime/active.json` to `claude_data/` first.

Changing or deleting an asset the running app still uses (a sound, a portrait)
breaks it until the restart, so don't leave that gap open.

A restart shows the overlay again if it was hidden (`Overlay hidden` in the
pane), and stops any birdsong. That is accepted; mention it.

## Commit and push freely

Commit finished work and push it to `origin main` without asking (Matan,
2026-12-29: "Just commit always ... You really only need to ask me if you're
pushing sensitive data"). The repo is public, so stop and ask first when a
commit would publish something sensitive: photos of him or anyone else, his
task data or anything else from `~/.etime`, keys, or personal details that are
not already public. Say in your report what you pushed.

## Testing without touching his data

Many `AppController` methods end in `save_active_tasks(self.tasks)`, which
rewrites `~/.etime/active.json` whole. Before any test that imports `main`:

```python
main.save_active_tasks = lambda tasks: None
main.append_to_history = lambda *a, **k: None
```

and compare the mtimes of `~/.etime/active.json` and `~/.etime/history.jsonl`
before and after. Run Qt tests with `QT_QPA_PLATFORM=offscreen`.
