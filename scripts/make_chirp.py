"""Synthesise the bird chirp etime plays when a task reaches its estimate.

Writes ``assets/chirp.wav``. It's a few short frequency sweeps in the 3.5-5.5 kHz
band a small songbird sings in: two rising "tweet"s, three quick falling notes,
and a little arched one to finish -- about a second, and quiet. Nothing here is
recorded; change the notes below and run it again to get a different bird.

    .venv/bin/python scripts/make_chirp.py && afplay assets/chirp.wav

To use a real recording instead, drop it at ``~/.etime/chime.aiff``; etime
prefers that file when it exists.
"""

from __future__ import annotations

import math
import struct
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import BUNDLED_CHIME_FILE  # noqa: E402

SAMPLE_RATE = 44_100
PEAK = 0.42          # of full scale -- it's a nudge, it shouldn't startle
TAIL_SECONDS = 0.08  # silence after the last note, so it doesn't end on a click


@dataclass
class Note:
    start: float            # seconds from the top
    duration: float         # seconds
    freqs: tuple[float, ...]  # Hz, visited in order and evenly spaced across the note
    gain: float             # relative loudness, 0-1


NOTES: list[Note] = [
    Note(start=0.00, duration=0.095, freqs=(3400.0, 4700.0), gain=0.80),
    Note(start=0.15, duration=0.095, freqs=(3550.0, 4950.0), gain=0.90),
    Note(start=0.36, duration=0.055, freqs=(5200.0, 4000.0), gain=0.65),
    Note(start=0.43, duration=0.055, freqs=(5400.0, 4100.0), gain=0.72),
    Note(start=0.50, duration=0.055, freqs=(5600.0, 4250.0), gain=0.80),
    Note(start=0.60, duration=0.160, freqs=(4300.0, 5050.0, 4450.0), gain=0.95),
]

# A real syrinx isn't a pure sine: a little second and third harmonic, and a fast
# shallow wobble in pitch, are most of what separates "bird" from "test tone".
HARMONICS: tuple[tuple[int, float], ...] = ((1, 1.0), (2, 0.12), (3, 0.04))
VIBRATO_HZ = 42.0
VIBRATO_DEPTH = 0.012


def _freq_at(note: Note, x: float) -> float:
    """Pitch at fraction ``x`` of the way through a note, gliding between its points."""
    segments = len(note.freqs) - 1
    pos = min(x * segments, segments - 1e-9)
    i = int(pos)
    frac = pos - i
    eased = (1 - math.cos(math.pi * frac)) / 2
    lo, hi = math.log(note.freqs[i]), math.log(note.freqs[i + 1])
    return math.exp(lo + (hi - lo) * eased)


def render(notes: list[Note]) -> list[float]:
    total = max(n.start + n.duration for n in notes) + TAIL_SECONDS
    out = [0.0] * int(total * SAMPLE_RATE)
    for note in notes:
        n_samples = int(note.duration * SAMPLE_RATE)
        first = int(note.start * SAMPLE_RATE)
        phase = 0.0
        for k in range(n_samples):
            x = k / n_samples
            t = k / SAMPLE_RATE
            freq = _freq_at(note, x) * (1 + VIBRATO_DEPTH * math.sin(2 * math.pi * VIBRATO_HZ * t))
            phase += 2 * math.pi * freq / SAMPLE_RATE
            # Raised-cosine window: starts and ends at exactly zero, so no clicks.
            envelope = math.sin(math.pi * x) ** 2
            sample = sum(w * math.sin(h * phase) for h, w in HARMONICS)
            out[first + k] += note.gain * envelope * sample
    loudest = max(abs(s) for s in out)
    return [s / loudest * PEAK for s in out]


def main() -> None:
    samples = render(NOTES)
    BUNDLED_CHIME_FILE.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(BUNDLED_CHIME_FILE), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(b"".join(struct.pack("<h", round(s * 32767)) for s in samples))
    print(f"Wrote {BUNDLED_CHIME_FILE} ({len(samples) / SAMPLE_RATE:.2f}s)")


if __name__ == "__main__":
    main()
