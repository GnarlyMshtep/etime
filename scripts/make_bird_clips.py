"""Cut the birdsong etime loops when a task reaches its estimate.

Each clip in ``assets/birds/`` is half a minute or so of a real field recording,
found through Wikimedia Commons. This script cuts that stretch out of the
original, takes off only the rumble at the very bottom (the place the bird was
recorded in is meant to stay audible), fades the ends so the loop comes round
softly, sets a quiet level, and encodes it as AAC. It also writes ``CREDITS.md``
next to the clips -- the recordings are Creative Commons, so the credit has to
travel with them.

    .venv/bin/python scripts/make_bird_clips.py --from claude_data/bird_recordings
    .venv/bin/python scripts/make_bird_clips.py --from claude_data/bird_recordings --apply

``--from`` is a folder holding the originals under the names in CLIPS below
(download each from its ``page``). Without ``--apply`` it only reports what it
would write; with it, the folder's old clips are replaced. To add a bird:
download a recording, add a Clip, re-run. etime picks up whatever audio files
are in the folder; the file name is the bird's name.
"""

from __future__ import annotations

import argparse
import array
import math
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import BIRDS_DIR  # noqa: E402

SAMPLE_RATE = 44_100
PEAK = 0.5                # of full scale: these loop, so they sit well back
HIGHPASS_HZ = 250.0       # wind and handling rumble go; water, leaves and distance stay
FADE_SECONDS = 0.8        # in and out, so the loop's seam is a breath and not a click
AAC_BITRATE = 96_000


@dataclass(frozen=True)
class Clip:
    name: str        # file stem; hyphens become spaces when the footer names the bird
    species: str
    source: str      # file name inside the --from folder
    start: float     # seconds into the original where the stretch starts
    end: float       # ...and where it ends (both chosen to fall between phrases)
    recordist: str
    licence: str
    licence_url: str
    page: str


CLIPS: tuple[Clip, ...] = (
    Clip(name="dawn-chorus", species="Blackbird (Turdus merula) and a garden full of others",
         source="dawn-chorus-DOC.wav", start=61.0, end=93.0,
         recordist="Department of Conservation (as credited on Wikimedia Commons)",
         licence="CC BY 4.0", licence_url="https://creativecommons.org/licenses/by/4.0",
         page="https://commons.wikimedia.org/wiki/File:04-blackbird-morning-chorus.wav"),
    Clip(name="robin", species="European Robin (Erithacus rubecula)",
         source="robin-XC507922.mp3", start=4.5, end=41.8,
         recordist="Marie-Lan Taÿ Pamart", licence="CC BY-SA 4.0",
         licence_url="https://creativecommons.org/licenses/by-sa/4.0",
         page="https://commons.wikimedia.org/wiki/File:Erithacus_rubecula_-_European_Robin_XC507922.mp3"),
    Clip(name="blackbird", species="Common Blackbird (Turdus merula)",
         source="blackbird-XC552186.mp3", start=0.2, end=25.0,
         recordist="Marie-Lan Taÿ Pamart", licence="CC BY-SA 4.0",
         licence_url="https://creativecommons.org/licenses/by-sa/4.0",
         page="https://commons.wikimedia.org/wiki/File:Turdus_merula_-_Common_Blackbird_XC552186.mp3"),
    Clip(name="chickadee", species="Black-capped Chickadee (Poecile atricapillus)",
         source="chickadee-XC70185.mp3", start=2.0, end=29.3,
         recordist="Jonathon Jongsma", licence="CC BY-SA 3.0",
         licence_url="https://creativecommons.org/licenses/by-sa/3.0",
         page="https://commons.wikimedia.org/wiki/File:Poecile_atricapillus_-_Black-capped_Chickadee_XC70185.mp3"),
    Clip(name="song-sparrow", species="Song Sparrow (Melospiza melodia)",
         source="song-sparrow-XC78059.mp3", start=0.8, end=37.4,
         recordist="Jonathon Jongsma", licence="CC BY-SA 3.0",
         licence_url="https://creativecommons.org/licenses/by-sa/3.0",
         page="https://commons.wikimedia.org/wiki/File:Melospiza_melodia_-_Song_Sparrow_XC78059.mp3"),
    Clip(name="cardinal", species="Northern Cardinal (Cardinalis cardinalis)",
         source="cardinal-XC75501.mp3", start=5.5, end=29.5,
         recordist="Jonathon Jongsma", licence="CC BY-SA 3.0",
         licence_url="https://creativecommons.org/licenses/by-sa/3.0",
         page="https://commons.wikimedia.org/wiki/File:Cardinalis_cardinalis_-_Northern_Cardinal_XC75501.mp3"),
)


def decode(*, source: Path, clip: Clip) -> list[float]:
    """The clip's stretch of the recording as mono floats at SAMPLE_RATE, via afconvert."""
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = Path(tmp) / "decoded.wav"
        subprocess.run(
            ["afconvert", "-f", "WAVE", "-d", f"LEI16@{SAMPLE_RATE}", "-c", "1",
             str(source), str(wav_path)],
            check=True)
        with wave.open(str(wav_path), "rb") as f:
            if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (1, 2, SAMPLE_RATE):
                raise ValueError(f"afconvert gave an unexpected format for {source}")
            first, last = int(clip.start * SAMPLE_RATE), int(clip.end * SAMPLE_RATE)
            if last > f.getnframes():
                raise ValueError(f"{clip.name}: {clip.start}-{clip.end}s runs past the end of {clip.source}")
            f.setpos(first)
            pcm = array.array("h")
            pcm.frombytes(f.readframes(last - first))
    return [s / 32768.0 for s in pcm]


def highpass(*, samples: list[float], cutoff_hz: float) -> list[float]:
    """One second-order Butterworth high-pass (the RBJ cookbook biquad)."""
    w0 = 2 * math.pi * cutoff_hz / SAMPLE_RATE
    alpha = math.sin(w0) / (2 * math.sqrt(0.5))
    cos_w0 = math.cos(w0)
    a0 = 1 + alpha
    b0, b1, b2 = (1 + cos_w0) / 2 / a0, -(1 + cos_w0) / a0, (1 + cos_w0) / 2 / a0
    a1, a2 = -2 * cos_w0 / a0, (1 - alpha) / a0
    out: list[float] = []
    x1 = x2 = y1 = y2 = 0.0
    for x in samples:
        y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        out.append(y)
        x2, x1, y2, y1 = x1, x, y1, y
    return out


def shape(*, samples: list[float], clip: Clip) -> list[float]:
    """Filtered, faded at both ends and set to PEAK."""
    samples = highpass(samples=samples, cutoff_hz=HIGHPASS_HZ)
    fade = int(FADE_SECONDS * SAMPLE_RATE)
    for i in range(fade):
        gain = i / fade
        samples[i] *= gain
        samples[-1 - i] *= gain
    loudest = max(abs(s) for s in samples)
    if loudest == 0:
        raise ValueError(f"{clip.name}: the cut is silent")
    return [s * PEAK / loudest for s in samples]


def write_m4a(*, path: Path, samples: list[float]) -> None:
    """Encode as AAC in an .m4a: a tenth the size of the WAV, and NSSound plays it."""
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = Path(tmp) / "clip.wav"
        pcm = array.array("h", (round(s * 32767) for s in samples))
        with wave.open(str(wav_path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(SAMPLE_RATE)
            f.writeframes(pcm.tobytes())
        subprocess.run(
            ["afconvert", "-f", "m4af", "-d", "aac", "-b", str(AAC_BITRATE),
             str(wav_path), str(path)],
            check=True)


def credits() -> str:
    lines = [
        "# Bird songs",
        "",
        "Each clip is a stretch of a field recording found through Wikimedia Commons",
        "(most are from xeno-canto). `scripts/make_bird_clips.py` trimmed it, filtered",
        "out the rumble below 250 Hz, faded the ends, lowered the level and encoded",
        "it as AAC. Each clip carries the same licence as the recording it comes from.",
        "",
    ]
    for clip in CLIPS:
        lines += [
            f"- `{clip.name}.m4a` -- {clip.species}, recorded by {clip.recordist}. "
            f"[{clip.licence}]({clip.licence_url}). "
            f"Seconds {clip.start:.2f}-{clip.end:.2f} of [the original]({clip.page}).",
        ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="source_dir", type=Path, required=True,
                        help="folder holding the original recordings")
    parser.add_argument("--apply", action="store_true", help="write the clips (default: report only)")
    args = parser.parse_args()

    missing = [c.source for c in CLIPS if not (args.source_dir / c.source).is_file()]
    if missing:
        sys.exit(f"ERROR: not in {args.source_dir}: {', '.join(missing)}")

    if args.apply:
        BIRDS_DIR.mkdir(parents=True, exist_ok=True)
        # The folder is this script's output, and etime plays every audio file
        # in it, so clips no longer in the table have to go.
        for old in BIRDS_DIR.iterdir():
            if old.suffix.lower() in (".m4a", ".wav"):
                print(f"Removing old clip {old.name}")
                old.unlink()
    for index, clip in enumerate(CLIPS, start=1):
        samples = shape(samples=decode(source=args.source_dir / clip.source, clip=clip), clip=clip)
        target = BIRDS_DIR / f"{clip.name}.m4a"
        print(f"[{index}/{len(CLIPS)}] {clip.name}: {len(samples) / SAMPLE_RATE:.1f}s "
              f"-> {target if args.apply else '(dry run)'}")
        if args.apply:
            write_m4a(path=target, samples=samples)
    if args.apply:
        (BIRDS_DIR / "CREDITS.md").write_text(credits())
        print(f"Wrote {BIRDS_DIR / 'CREDITS.md'}")
    else:
        print("Dry run: nothing written. Add --apply to write the clips.")


if __name__ == "__main__":
    main()
