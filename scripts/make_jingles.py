"""Write the little chiptune jingles etime plays when a task is completed.

Two sets go into ``assets/jingles/``: ``done-*.wav``, half a second or so for
any completion, and ``ambitious-*.wav``, a longer flourish with a bass note for
finishing inside the ambitious time. The app picks one of the right set at
random. They are synthesised here from nothing but the standard library, so to
change a tune, edit the notes below and run it again:

    python3 scripts/make_jingles.py            # says what it would write
    python3 scripts/make_jingles.py --apply    # writes assets/jingles/

The voices are rounded-off square and triangle waves -- an old games console
heard through a cushion -- because the plain ones are harsh, and nothing in
etime is supposed to be harsh any more.
"""

from __future__ import annotations

import argparse
import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path

RATE = 44_100
JINGLES_DIR = Path(__file__).resolve().parent.parent / "assets" / "jingles"

PEAK = 0.42                 # loudest sample, of full scale
MAX_HARMONIC_HZ = 7_000.0   # nothing above this: it is what makes a square wave bite
MAX_HARMONICS = 9
ATTACK_SECONDS = 0.004
RELEASE_SECONDS = 0.03
ECHOES: tuple[tuple[float, float], ...] = ((0.115, 0.26), (0.23, 0.10))  # (seconds later, gain)
TAIL_SECONDS = 0.30         # room for the echoes after the last note ends

SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


@dataclass(frozen=True)
class Note:
    pitch: str            # "C5", "F#4"
    at: float             # seconds from the start
    rings: float          # seconds it sounds for
    voice: str = "lead"   # "lead" (rounded square) or "bass" (triangle)
    gain: float = 1.0


@dataclass(frozen=True)
class Jingle:
    name: str             # the file is <name>.wav
    notes: tuple[Note, ...]


def frequency(*, pitch: str) -> float:
    """'A4' -> 440.0."""
    letter, rest = pitch[0], pitch[1:]
    sharp = rest.startswith("#")
    octave = int(rest[1:] if sharp else rest)
    midi = 12 * (octave + 1) + SEMITONES[letter] + (1 if sharp else 0)
    return 440.0 * 2 ** ((midi - 69) / 12)


def run(*, pitches: tuple[str, ...], start: float, step: float, rings: float,
        last_rings: float, gain: float = 1.0) -> tuple[Note, ...]:
    """Notes one after another, ``step`` apart; the last one is left to ring."""
    return tuple(
        Note(pitch=pitch, at=start + index * step,
             rings=last_rings if index == len(pitches) - 1 else rings, gain=gain)
        for index, pitch in enumerate(pitches)
    )


def chord(*, pitches: tuple[str, ...], at: float, rings: float, gain: float = 0.6,
          voice: str = "lead") -> tuple[Note, ...]:
    return tuple(Note(pitch=pitch, at=at, rings=rings, gain=gain, voice=voice) for pitch in pitches)


JINGLES: tuple[Jingle, ...] = (
    # --- any completion: short, light, over before you've looked up
    Jingle(name="done-hop", notes=(
        Note(pitch="G5", at=0.00, rings=0.10),
        Note(pitch="D6", at=0.09, rings=0.42),
    )),
    Jingle(name="done-climb", notes=run(
        pitches=("C5", "E5", "G5", "C6"), start=0.0, step=0.07, rings=0.09, last_rings=0.45)),
    Jingle(name="done-tada", notes=(
        Note(pitch="G5", at=0.00, rings=0.08),
        *chord(pitches=("C6", "E6"), at=0.13, rings=0.50, gain=0.75),
        Note(pitch="C4", at=0.13, rings=0.40, voice="bass", gain=0.7),
    )),
    Jingle(name="done-skip", notes=run(
        pitches=("E5", "G5", "A5", "C6", "E6"), start=0.0, step=0.065, rings=0.08,
        last_rings=0.42)),
    Jingle(name="done-twinkle", notes=run(
        pitches=("D6", "A5", "D6", "F#6"), start=0.0, step=0.08, rings=0.10, last_rings=0.45)),
    Jingle(name="done-bounce", notes=(
        Note(pitch="F5", at=0.00, rings=0.09),
        Note(pitch="A5", at=0.10, rings=0.09),
        Note(pitch="F5", at=0.20, rings=0.09),
        Note(pitch="C6", at=0.30, rings=0.42),
    )),

    # --- inside the ambitious time: a proper flourish
    Jingle(name="ambitious-fanfare", notes=(
        *run(pitches=("G4", "C5", "E5", "G5"), start=0.0, step=0.09, rings=0.11, last_rings=0.16),
        Note(pitch="E5", at=0.50, rings=0.11),
        Note(pitch="G5", at=0.62, rings=0.11),
        Note(pitch="C6", at=0.74, rings=0.95),
        *chord(pitches=("E5", "G5"), at=0.74, rings=0.95, gain=0.45),
        Note(pitch="C3", at=0.00, rings=0.45, voice="bass", gain=0.8),
        Note(pitch="G3", at=0.50, rings=0.22, voice="bass", gain=0.8),
        Note(pitch="C3", at=0.74, rings=0.95, voice="bass", gain=0.9),
    )),
    Jingle(name="ambitious-run", notes=(
        *run(pitches=("C4", "E4", "G4", "C5", "E5", "G5", "C6", "E6"), start=0.0, step=0.06,
             rings=0.08, last_rings=0.12),
        *chord(pitches=("C6", "E6", "G6"), at=0.52, rings=1.0, gain=0.6),
        Note(pitch="C3", at=0.52, rings=1.0, voice="bass", gain=0.9),
    )),
    Jingle(name="ambitious-cadence", notes=(
        *run(pitches=("F4", "A4", "C5", "F5"), start=0.00, step=0.07, rings=0.10, last_rings=0.14),
        *run(pitches=("G4", "B4", "D5", "G5"), start=0.34, step=0.07, rings=0.10, last_rings=0.14),
        *run(pitches=("C5", "E5", "G5", "C6"), start=0.68, step=0.07, rings=0.10, last_rings=0.95),
        Note(pitch="E6", at=0.96, rings=0.70, gain=0.6),
        Note(pitch="F2", at=0.00, rings=0.32, voice="bass", gain=0.9),
        Note(pitch="G2", at=0.34, rings=0.32, voice="bass", gain=0.9),
        Note(pitch="C3", at=0.68, rings=1.0, voice="bass", gain=0.9),
    )),
    Jingle(name="ambitious-bells", notes=(
        *run(pitches=("D5", "F#5", "A5", "D6", "B5", "A5"), start=0.0, step=0.10, rings=0.14,
             last_rings=0.14),
        *chord(pitches=("D6", "F#6"), at=0.62, rings=1.0, gain=0.7),
        Note(pitch="A5", at=0.62, rings=1.0, gain=0.4),
        Note(pitch="D3", at=0.00, rings=0.55, voice="bass", gain=0.8),
        Note(pitch="D3", at=0.62, rings=1.0, voice="bass", gain=0.9),
    )),
    Jingle(name="ambitious-sunrise", notes=(
        *run(pitches=("A4", "C#5", "E5", "F#5", "A5", "C#6"), start=0.0, step=0.085, rings=0.11,
             last_rings=0.16),
        *run(pitches=("C#5", "E5", "A5"), start=0.17, step=0.17, rings=0.15, last_rings=0.15,
             gain=0.4),
        Note(pitch="E6", at=0.56, rings=0.14),
        *chord(pitches=("A5", "C#6", "A6"), at=0.72, rings=1.0, gain=0.6),
        Note(pitch="A2", at=0.00, rings=0.60, voice="bass", gain=0.9),
        Note(pitch="A2", at=0.72, rings=1.0, voice="bass", gain=0.9),
    )),
)


def voice_sample(*, voice: str, hz: float, seconds: float) -> float:
    """One sample of a band-limited square ("lead") or triangle ("bass") wave, about -1..1."""
    phase = 2.0 * math.pi * hz * seconds
    total = 0.0
    for index in range(MAX_HARMONICS):
        harmonic = 2 * index + 1  # both waves are odd harmonics only
        if harmonic * hz > MAX_HARMONIC_HZ:
            break
        if voice == "lead":
            total += math.sin(harmonic * phase) / harmonic
        elif voice == "bass":
            total += (-1.0) ** index * math.sin(harmonic * phase) / (harmonic * harmonic)
        else:
            raise ValueError(f"unknown voice {voice!r}")
    return total


def render(*, jingle: Jingle) -> list[float]:
    """The jingle as mono samples at RATE, echoes added, peak at PEAK."""
    length = max(note.at + note.rings for note in jingle.notes) + TAIL_SECONDS
    dry = [0.0] * int(length * RATE)
    for note in jingle.notes:
        hz = frequency(pitch=note.pitch)
        # A plucked shape: quick in, then dying away over the note's own length.
        decay = note.rings / 2.2
        first = int(note.at * RATE)
        for offset in range(int(note.rings * RATE)):
            t = offset / RATE
            envelope = min(1.0, t / ATTACK_SECONDS) * math.exp(-t / decay)
            envelope *= min(1.0, (note.rings - t) / RELEASE_SECONDS)
            dry[first + offset] += note.gain * envelope * voice_sample(voice=note.voice, hz=hz, seconds=t)

    wet = list(dry)
    for delay, gain in ECHOES:
        shift = int(delay * RATE)
        for index in range(shift, len(wet)):
            wet[index] += gain * dry[index - shift]

    peak = max(abs(sample) for sample in wet)
    if peak == 0.0:
        raise ValueError(f"{jingle.name} is silent")
    return [sample * PEAK / peak for sample in wet]


def write_wav(*, samples: list[float], path: Path) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(b"".join(struct.pack("<h", round(sample * 32767)) for sample in samples))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write the files (default: only list them)")
    args = parser.parse_args()

    names = [jingle.name for jingle in JINGLES]
    if len(set(names)) != len(names):
        raise ValueError("two jingles share a name")

    if args.apply:
        JINGLES_DIR.mkdir(parents=True, exist_ok=True)
        for old in JINGLES_DIR.glob("*.wav"):
            old.unlink()
    for index, jingle in enumerate(JINGLES, start=1):
        samples = render(jingle=jingle)
        seconds = len(samples) / RATE
        if args.apply:
            write_wav(samples=samples, path=JINGLES_DIR / f"{jingle.name}.wav")
        print(f"[{index}/{len(JINGLES)}] {jingle.name}.wav  {seconds:.2f}s  {len(jingle.notes)} notes"
              f"{'' if args.apply else '  (not written)'}")
    print(f"Wrote {len(JINGLES)} jingles to {JINGLES_DIR}" if args.apply
          else "Nothing written. Pass --apply to write them.")


if __name__ == "__main__":
    main()
