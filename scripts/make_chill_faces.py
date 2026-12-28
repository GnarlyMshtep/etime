"""Cut small face portraits out of a folder of photos, for the overlay's chill footer.

The overlay keeps a little pixelated you at the bottom, saying something to take
the edge off (see chill_buddy.py). This makes the portraits it draws from:

    .venv/bin/python scripts/make_chill_faces.py --from ~/Pictures/headshots --apply

Each photo is run through macOS's own face detector (Core Image -- nothing leaves
the machine), cropped to a square around the largest face with some room for
hair and shoulders, and saved at 96x96 into ``assets/faces/``. Those crops are
committed with the repo; the originals are only read.
The pixelating itself happens when the overlay draws them, so how chunky they
look is a config constant (CHILL_FACE_GRID), not something baked in here.

Without --apply it only reports what it would cut. Photos with no detectable
face are listed and skipped.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from Foundation import NSURL  # noqa: E402
from PyQt6.QtCore import QRect, Qt  # noqa: E402
from PyQt6.QtGui import QGuiApplication, QImage, QImageReader  # noqa: E402
from Quartz import (  # noqa: E402
    CIDetector, CIDetectorAccuracy, CIDetectorAccuracyHigh, CIDetectorTypeFace, CIImage,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import CHILL_FACES_DIR  # noqa: E402

PORTRAIT_PX = 96
PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic"}
# The detector's box runs roughly eyebrows-to-chin. This much of it on a side
# takes in the hair and a bit of shoulder; the nudge upward favours hair over
# collar.
CROP_SCALE = 1.8
CROP_RAISE = 0.07


@dataclass
class FaceBox:
    """A detected face in image pixels, origin at the top-left (Qt's convention)."""
    x: float
    y: float
    width: float
    height: float

    @property
    def area(self) -> float:
        return self.width * self.height


def largest_face(*, path: Path, detector: CIDetector) -> Optional[FaceBox]:
    image = CIImage.imageWithContentsOfURL_(NSURL.fileURLWithPath_(str(path)))
    if image is None:
        sys.exit(f"Core Image could not read {path}")
    # Detect on the image as it's meant to be seen, so the box lines up with
    # what Qt loads below (which also applies the EXIF rotation).
    orientation = int((image.properties() or {}).get("Orientation", 1))
    image = image.imageByApplyingOrientation_(orientation)
    extent = image.extent()
    boxes: list[FaceBox] = []
    for feature in detector.featuresInImage_(image):
        b = feature.bounds()
        # Core Image counts y from the bottom edge.
        boxes.append(FaceBox(
            x=b.origin.x - extent.origin.x,
            y=extent.size.height - (b.origin.y - extent.origin.y) - b.size.height,
            width=b.size.width,
            height=b.size.height,
        ))
    return max(boxes, key=lambda f: f.area) if boxes else None


def crop_rect(*, face: FaceBox, image_width: int, image_height: int) -> QRect:
    """The square to keep: centred on the face, pushed back inside the photo if it spills."""
    side = min(CROP_SCALE * max(face.width, face.height), image_width, image_height)
    left = face.x + face.width / 2 - side / 2
    top = face.y + face.height / 2 - side / 2 - CROP_RAISE * side
    left = max(0.0, min(left, image_width - side))
    top = max(0.0, min(top, image_height - side))
    return QRect(round(left), round(top), round(side), round(side))


def cut_portrait(*, path: Path, face: FaceBox) -> QImage:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        sys.exit(f"Qt could not read {path}: {reader.errorString()}")
    rect = crop_rect(face=face, image_width=image.width(), image_height=image.height())
    return image.copy(rect).scaled(
        PORTRAIT_PX, PORTRAIT_PX,
        Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation,
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="source", required=True, type=Path,
                    help="folder of photos to cut faces out of")
    ap.add_argument("--apply", action="store_true", help="write the portraits")
    args = ap.parse_args()

    source: Path = args.source.expanduser()
    if not source.is_dir():
        sys.exit(f"{source} is not a folder")
    photos = sorted(p for p in source.iterdir() if p.suffix.lower() in PHOTO_SUFFIXES)
    if not photos:
        sys.exit(f"no photos ({', '.join(sorted(PHOTO_SUFFIXES))}) in {source}")

    app = QGuiApplication(sys.argv)  # noqa: F841 -- Qt's image plugins want one to exist
    detector = CIDetector.detectorOfType_context_options_(
        CIDetectorTypeFace, None, {CIDetectorAccuracy: CIDetectorAccuracyHigh})

    if args.apply:
        CHILL_FACES_DIR.mkdir(parents=True, exist_ok=True)
        stale = sorted(CHILL_FACES_DIR.glob("face_*.png"))
        for old in stale:
            old.unlink()
        if stale:
            print(f"Cleared {len(stale)} earlier portraits from {CHILL_FACES_DIR}")

    written = 0
    skipped: list[str] = []
    for i, photo in enumerate(photos, start=1):
        face = largest_face(path=photo, detector=detector)
        if face is None:
            skipped.append(photo.name)
            print(f"[{i}/{len(photos)}] {photo.name}: no face found, skipped")
            continue
        if args.apply:
            out = CHILL_FACES_DIR / f"face_{written + 1:02d}.png"
            if not cut_portrait(path=photo, face=face).save(str(out)):
                sys.exit(f"could not write {out}")
        written += 1
        if i % 10 == 0 or i == len(photos):
            print(f"[{i}/{len(photos)}] {written} faces so far")

    verb = "Wrote" if args.apply else "Would write"
    print(f"\n{verb} {written} portraits to {CHILL_FACES_DIR}")
    if skipped:
        print(f"Skipped {len(skipped)} with no detectable face: {', '.join(skipped)}")
    if not args.apply:
        print("(dry run -- pass --apply to write)")


if __name__ == "__main__":
    main()
