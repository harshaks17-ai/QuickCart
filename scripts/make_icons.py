"""Generate PWA PNG icons from the Scan2Go mark."""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "web" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

BG_TOP = (27, 15, 56)
BG_BOTTOM = (5, 2, 12)
EDGE = (167, 139, 250)
EDGE2 = (232, 121, 249)
CYAN = (103, 232, 249)
CORE = (139, 92, 246)


def gradient(size: int) -> Image.Image:
    img = Image.new("RGB", (size, size), BG_BOTTOM)
    px = img.load()
    for y in range(size):
        t = y / max(1, size - 1)
        for x in range(size):
            r = int(BG_TOP[0] * (1 - t) + BG_BOTTOM[0] * t)
            g = int(BG_TOP[1] * (1 - t) + BG_BOTTOM[1] * t)
            b = int(BG_TOP[2] * (1 - t) + BG_BOTTOM[2] * t)
            px[x, y] = (r, g, b)
    return img


def draw_mark(size: int, inset: float = 0.22, rounded: bool = True) -> Image.Image:
    img = gradient(size).convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")
    c = size / 2
    outer = size * (0.5 - inset)
    w = max(2, int(size * 0.045))

    def ring(radius, color, width):
        d.rounded_rectangle(
            [c - radius, c - radius, c + radius, c + radius],
            radius=max(4, int(radius * 0.22)),
            outline=color,
            width=width,
        )

    ring(outer, EDGE + (255,), w)
    ring(outer * 0.6, CYAN + (225,), max(2, int(w * 0.8)))

    k = outer * 0.22
    d.rounded_rectangle([c - k, c - k, c + k, c + k], radius=max(2, int(k * 0.4)), fill=CORE + (255,))

    by = c + outer * 0.72
    d.line([c - outer * 0.92, by, c + outer * 0.92, by], fill=EDGE2 + (255,), width=max(2, int(size * 0.018)))

    if not rounded:
        pass
    return img


def main() -> None:
    for size, name in ((192, "icon-192.png"), (512, "icon-512.png")):
        draw_mark(size).save(OUT / name)

    maskable = gradient(512).convert("RGBA")
    d = ImageDraw.Draw(maskable, "RGBA")
    c = 256
    outer = 150
    d.rounded_rectangle([c - outer, c - outer, c + outer, c + outer], radius=46, outline=EDGE + (255,), width=20)
    d.rounded_rectangle([c - 90, c - 90, c + 90, c + 90], radius=34, outline=CYAN + (230,), width=16)
    d.rounded_rectangle([c - 34, c - 34, c + 34, c + 34], radius=16, fill=CORE + (255,))
    d.line([c - 140, c + 108, c + 140, c + 108], fill=EDGE2 + (255,), width=9)
    maskable.save(OUT / "icon-maskable.png")
    print("icons written to", OUT)


if __name__ == "__main__":
    main()