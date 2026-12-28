"""Sound playback: the estimate chime, the later nudge, and the completion sounds."""

import os
from AppKit import NSSound

from config import (
    ALARM_FILE, CHIME_FILE, BUNDLED_CHIME_FILE, CHIME_VOLUME, NUDGE_VOLUME,
    SUCCESS_SOUND_FILE, AMBITIOUS_SOUND_FILE,
)


_current_sound = None  # Keep reference to prevent garbage collection


def _play_once(sound, *, volume: float) -> None:
    """Play ``sound`` a single time. Nothing in etime loops any more."""
    global _current_sound
    stop_alarm()
    sound.setLoops_(False)
    sound.setVolume_(volume)
    sound.play()
    _current_sound = sound


def play_estimate_chime() -> None:
    """A bird chirp, once: the task has reached its estimate.

    This used to be an alarm that rang until it was dismissed. An estimate is a
    guess, though, and reaching it is worth knowing about, not worth being rung
    at -- so it's one soft sound and then silence, with nothing to dismiss.

    Plays ~/.etime/chime.aiff if you've put one there, else the bundled chirp.
    """
    custom_path = os.path.expanduser(str(CHIME_FILE))
    path = custom_path if os.path.exists(custom_path) else str(BUNDLED_CHIME_FILE)
    if not os.path.exists(path):
        print(f"ERROR: no chime to play -- {BUNDLED_CHIME_FILE} is missing "
              f"(run scripts/make_chirp.py to rebuild it)")
        return
    sound = NSSound.alloc().initWithContentsOfFile_byReference_(path, True)
    if not sound:
        print(f"ERROR: could not load chime {path}")
        return
    _play_once(sound, volume=CHIME_VOLUME)
    print(f"Chime: {os.path.basename(path)}")


def play_overtime_nudge() -> None:
    """A quiet ping, once: the estimate has gone by again (2x, 3x, ...).

    The old alarm's sound -- ~/.etime/alarm.aiff if present, else the system
    "Ping" -- but played a single time and well under full volume.
    """
    custom_path = os.path.expanduser(str(ALARM_FILE))
    if os.path.exists(custom_path):
        sound = NSSound.alloc().initWithContentsOfFile_byReference_(custom_path, True)
        if sound:
            _play_once(sound, volume=NUDGE_VOLUME)
            print("Nudge: custom alarm sound, once")
            return
        print(f"Warning: could not load custom alarm {custom_path}; using system Ping")

    # soundNamed_ hands back one shared instance; copy it so the volume set here
    # doesn't follow the sound around to anything else that plays "Ping".
    shared = NSSound.soundNamed_("Ping")
    if not shared:
        print("ERROR: could not load system sound 'Ping'")
        return
    _play_once(shared.copy(), volume=NUDGE_VOLUME)
    print("Nudge: system Ping, once")


def stop_alarm() -> None:
    """Cut off the chime or nudge if one is still sounding."""
    global _current_sound

    if _current_sound:
        try:
            if _current_sound.isPlaying():
                _current_sound.stop()
        except Exception as e:
            print(f"Warning: Failed to stop sound: {e}")
        _current_sound = None


def play_success_sound() -> None:
    """
    Play a short success sound when task is completed.

    Tries custom sound (~/.etime/success.aiff) first,
    falls back to system "Hero" sound.
    """
    # Try custom success sound
    custom_path = os.path.expanduser(str(SUCCESS_SOUND_FILE))
    if os.path.exists(custom_path):
        try:
            sound = NSSound.alloc().initWithContentsOfFile_byReference_(
                custom_path, True
            )
            if sound:
                sound.play()
                print("Playing custom success sound")
                return
        except Exception as e:
            print(f"Warning: Failed to play custom success sound: {e}")

    # Fall back to system sound - use Purr for regular completion
    for sound_name in ("Purr", "Hero"):
        try:
            sound = NSSound.soundNamed_(sound_name)
            if sound:
                sound.play()
                print(f"Playing system success sound '{sound_name}'")
                return
        except Exception as e:
            print(f"Warning: Failed to play '{sound_name}': {e}")

    print("Warning: Could not play any success sound")


def play_ambitious_success_sound() -> None:
    """
    Play a triumphant sound when completing a task within ambitious time.

    Tries custom sound (~/.etime/ambitious.aiff) first,
    falls back to system "Purr" sound (more celebratory than "Hero").
    """
    # Try custom ambitious sound
    custom_path = os.path.expanduser(str(AMBITIOUS_SOUND_FILE))
    if os.path.exists(custom_path):
        try:
            sound = NSSound.alloc().initWithContentsOfFile_byReference_(
                custom_path, True
            )
            if sound:
                sound.play()
                print("Playing custom ambitious success sound")
                return
        except Exception as e:
            print(f"Warning: Failed to play custom ambitious sound: {e}")

    # Fall back to system sound - use Glass (more celebratory) for ambitious
    for sound_name in ("Glass", "Purr", "Hero"):
        try:
            sound = NSSound.soundNamed_(sound_name)
            if sound:
                sound.play()
                print(f"Playing system ambitious sound '{sound_name}'")
                return
        except Exception as e:
            print(f"Warning: Failed to play '{sound_name}': {e}")

    print("Warning: Could not play any ambitious success sound")
