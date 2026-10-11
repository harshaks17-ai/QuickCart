"""Trim the dead margin off each brand mark so it fills its tile.

Favicons ship as a logo floating in the middle of a square canvas. Left as is,
the artwork renders tiny inside the app tile. This crops each image to its
content bounds, then re-centres it on a white square with a small even margin.

Run: .venv\\Scripts\\python.exe scripts\\trim_logos.py
"""
from __future__ import annotations

import pathlib
import sys

from PIL import Image, ImageChops

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOGO_DIR = ROOT / "web" / "logos"
MARGIN = 10  # percent of the final canvas kept as breathing room
NEAR_WHITE = 248


def content_bbox(img: Image.Image) -> tuple[int, int, int, int] | None:
    """Bounding box of the actual artwork.

    Background is either transparent or near-white. Flattening an RGBA png to
    RGB first turns its alpha into black, so the alpha channel has to be read
    on its own. A logo drawn in white on transparency has no ink at all, hence
    the fallback to the alpha silhouette.
    """
    rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    opaque = alpha.point(lambda p: 255 if p > 16 else 0)

    rgb = rgba.convert("RGB")
    diff = ImageChops.difference(rgb, Image.new("RGB", rgb.size, (255, 255, 255))).convert("L")
    inked = diff.point(lambda p: 255 if p > (255 - NEAR_WHITE) else 0)

    visible_ink = ImageChops.multiply(inked, opaque)
    box = visible_ink.getbbox()
    if box is not None and _area(box) >= (rgba.width * rgba.height) * 0.005:
        return box
    return opaque.getbbox()


def _area(box: tuple[int, int, int, int]) -> int:
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def trim(path: pathlib.Path) -> str:
    img = Image.open(path)
    before = img.size
    box = content_bbox(img)
    if box is None:
        return f"{path.name}: blank, skipped"

    cropped = img.crop(box)
    w, h = cropped.size
    pad = int(max(w, h) * MARGIN / 100)
    side = max(w, h) + 2 * pad

    is_jpeg = path.suffix.lower() in {".jpg", ".jpeg"}
    if is_jpeg:
        canvas = Image.new("RGB", (side, side), (255, 255, 255))
        canvas.paste(cropped.convert("RGB"), ((side - w) // 2, (side - h) // 2))
        canvas.save(path, "JPEG", quality=92)
    else:
        canvas = Image.new("RGBA", (side, side), (255, 255, 255, 0))
        canvas.paste(cropped.convert("RGBA"), ((side - w) // 2, (side - h) // 2))
        canvas.save(path, "PNG", optimize=True)
    return f"{path.name}: {before[0]}x{before[1]} -> {side}x{side} (content {w}x{h})"


def main() -> int:
    if not LOGO_DIR.is_dir():
        print("no logos directory", LOGO_DIR)
        return 1
    for f in sorted(LOGO_DIR.iterdir()):
        if f.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            print(trim(f))
    return 0


if __name__ == "__main__":
    sys.exit(main())