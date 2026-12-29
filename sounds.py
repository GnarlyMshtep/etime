"""Sound playback: the birdsong that starts at an estimate, and the completion sounds."""

import os
import random
from pathlib import Path
from typing import Optional

from AppKit import NSSound

from config import (
    BIRDS_DIR, CHIME_FILE, CHIME_VOLUME,
    JINGLES_DIR, JINGLE_VOLUME,
    SUCCESS_SOUND_FILE, AMBITIOUS_SOUND_FILE,
)


_current_sound = None  # Keep reference to prevent garbage collection
_current_bird: Optional[str] = None   # who is singing right now, if anyone
_last_clip: Optional[Path] = None
_rng = random.Random()
_jingle_sound = None  # the completion jingle that is playing, same reason
_last_jingle: dict[str, Path] = {}  # per kind, so the same one never plays twice running

BIRD_CLIP_SUFFIXES = (".m4a", ".wav", ".aiff", ".mp3")


def bird_clips() -> list[Path]:
    """The songs on hand: every audio file in the birds folder."""
    if not BIRDS_DIR.is_dir():
        return []
    return sorted(p for p in BIRDS_DIR.iterdir() if p.suffix.lower() in BIRD_CLIP_SUFFIXES)


def bird_name(*, clip: Path) -> str:
    """'hermit-thrush.m4a' -> 'hermit thrush'."""
    return clip.stem.replace("-", " ").replace("_", " ")


def birdsong_playing() -> bool:
    return bool(_current_sound) and bool(_current_sound.isPlaying())


def start_birdsong() -> Optional[str]:
    """Quiet birdsong, on a loop, until stop_alarm(): a task has reached its estimate.

    Half a minute or so of a real bird with the place it was recorded in still
    around it, played well under full volume and repeated until it is
    acknowledged (the quiet hotkey, pausing or completing the task). It loops
    because a single phrase is gone if you've stepped away from the desk; it is
    gentle because an estimate is a guess, and running past one is worth knowing
    about, not worth being rung at. A different bird each time.

    If birds are already singing they are left to it. Returns the name of the
    bird now singing, for the footer to mention -- None when none is:
    ~/.etime/chime.aiff, if you've put one there, loops instead of the birds.
    """
    global _current_sound, _current_bird, _last_clip

    if birdsong_playing():
        return _current_bird

    custom_path = Path(os.path.expanduser(str(CHIME_FILE)))
    clip: Optional[Path] = None
    if custom_path.exists():
        path = custom_path
    else:
        clips = bird_clips()
        if not clips:
            print(f"ERROR: no bird songs in {BIRDS_DIR} -- nothing will sound at an estimate "
                  f"(rebuild them with scripts/make_bird_clips.py)")
            return None
        clip = _rng.choice([c for c in clips if c != _last_clip] or clips)
        path = clip

    sound = NSSound.alloc().initWithContentsOfFile_byReference_(str(path), True)
    if not sound:
        print(f"ERROR: could not load {path}")
        return None
    stop_alarm()
    sound.setLoops_(True)
    sound.setVolume_(CHIME_VOLUME)
    sound.play()
    _current_sound = sound
    if clip is None:
        _current_bird = None
        print(f"Chime: {path.name} (custom), looping")
    else:
        _last_clip = clip
        _current_bird = bird_name(clip=clip)
        print(f"Birdsong: {_current_bird}, looping")
    return _current_bird


def stop_alarm() -> None:
    """Quiet the birds."""
    global _current_sound, _current_bird

    if _current_sound:
        try:
            if _current_sound.isPlaying():
                _current_sound.stop()
                print("Birdsong stopped")
        except Exception as e:
            print(f"Warning: Failed to stop sound: {e}")
        _current_sound = None
    _current_bird = None


def jingles(*, kind: str) -> list[Path]:
    """The bundled jingles of one kind ("done" or "ambitious"), sorted."""
    return sorted(JINGLES_DIR.glob(f"{kind}-*.wav"))


def _play_completion(*, kind: str, custom: Path) -> Optional[str]:
    """Play the user's own file for this kind if there is one, else a random jingle.

    Returns the name of what was played (None if nothing could be).
    """
    global _jingle_sound
    if custom.exists():
        choice = custom
    else:
        choices = jingles(kind=kind)
        if not choices:
            print(f"ERROR: no {kind} jingle to play (looked in {JINGLES_DIR} and for {custom})")
            return None
        fresh = [path for path in choices if path != _last_jingle.get(kind)]
        choice = _rng.choice(fresh or choices)
        _last_jingle[kind] = choice
    sound = NSSound.alloc().initWithContentsOfFile_byReference_(str(choice), True)
    if sound is None:
        print(f"ERROR: could not load {choice}")
        return None
    sound.setVolume_(JINGLE_VOLUME)
    sound.play()
    _jingle_sound = sound  # held so it isn't collected mid-note
    print(f"Jingle: {choice.stem}")
    return choice.stem


def play_success_sound() -> Optional[str]:
    """A short cheerful jingle for a completed task (or ~/.etime/success.aiff)."""
    return _play_completion(kind="done", custom=SUCCESS_SOUND_FILE)


def play_ambitious_success_sound() -> Optional[str]:
    """The longer flourish for finishing inside the ambitious time (or ~/.etime/ambitious.aiff)."""
    return _play_completion(kind="ambitious", custom=AMBITIOUS_SOUND_FILE)
