"""Generate the Scan2Go PWA icons from the Daylight aperture-lens mark."""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "web" / "icons"
OUT.mkdir(parents=True, exist_ok=True)

PAPER = (251, 249, 246)
INK = (20, 24, 31)
SIGNAL = (255, 90, 31)
TEAL = (14, 143, 143)


def base(size: int, radius_ratio: float = 0.22) -> Image.Image:
    """Ink plate on a paper corner, matching the on-screen mark."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(size * radius_ratio)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=INK + (255,))
    return img


def draw_mark(size: int, pad: float = 0.20) -> Image.Image:
    img = base(size)
    d = ImageDraw.Draw(img, "RGBA")
    c = size / 2
    outer = size * (0.5 - pad)
    w = max(2, int(size * 0.042))

    # aperture iris: three arcs, each a different colour and offset
    for k, (frac, colour, start) in enumerate(
        ((0.0, SIGNAL + (255,), 20), (1.35, TEAL + (235,), 140), (2.7, (255, 154, 107, 210), 250))
    ):
        bbox = [c - outer * frac, c - outer * frac, c + outer * frac, c + outer * frac]
        d.arc(bbox, start=start, end=start + 82, fill=colour, width=w)

    # lens
    d.ellipse([c - outer * 0.62, c - outer * 0.62, c + outer * 0.62, c + outer * 0.62],
              outline=(255, 255, 255, 235), width=max(2, int(w * 0.8)))
    d.ellipse([c - outer * 0.3, c - outer * 0.3, c + outer * 0.3, c + outer * 0.3], fill=SIGNAL + (255,))

    # barcode bars inside the lens
    for i, dx in enumerate((-0.16, -0.06, 0.06, 0.16)):
        bw = size * 0.016 if i % 2 == 0 else size * 0.012
        x = c + outer * dx
        d.rounded_rectangle([x - bw / 2, c - outer * 0.2, x + bw / 2, c + outer * 0.2],
                            radius=bw / 2, fill=(255, 255, 255, 245))

    # scan beam
    d.rounded_rectangle([size * 0.12, c - size * 0.022, size * 0.88, c + size * 0.022],
                        radius=size * 0.022, fill=(255, 255, 255, 250))
    d.rounded_rectangle([size * 0.12, c - size * 0.05, size * 0.88, c + size * 0.05],
                        radius=size * 0.05, fill=SIGNAL + (70,))
    return img


def main() -> None:
    for size, name in ((192, "icon-192.png"), (512, "icon-512.png")):
        draw_mark(size).save(OUT / name)

    # maskable: same mark, smaller, on the plate, safe-zone aware
    img = base(512, radius_ratio=0.0)
    d = ImageDraw.Draw(img, "RGBA")
    c = 256
    for start, colour in ((20, SIGNAL + (255,)), (140, TEAL + (255,)), (250, (255, 154, 107, 255))):
        d.arc([c - 132, c - 132, c + 132, c + 132], start=start, end=start + 82, fill=colour, width=18)
    d.ellipse([c - 84, c - 84, c + 84, c + 84], outline=(255, 255, 255, 240), width=14)
    d.ellipse([c - 40, c - 40, c + 40, c + 40], fill=SIGNAL + (255,))
    d.rounded_rectangle([c - 150, c - 10, c + 150, c + 10], radius=10, fill=(255, 255, 255, 250))
    img.save(OUT / "icon-maskable.png")
    print("icons written to", OUT)


if __name__ == "__main__":
    main()