"""Generate pdf_utility/assets/icon.png and icon.ico.  Run: python tools/make_icon.py"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "pdf_utility" / "assets"
SIZE = 512


def load_font(size):
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    # Diagonal indigo -> violet gradient, masked to a rounded square.
    grad = Image.new("RGBA", (SIZE, SIZE))
    px = grad.load()
    a, b = (79, 70, 229), (147, 51, 234)
    for y in range(SIZE):
        for x in range(SIZE):
            t = (x + y) / (2 * SIZE)
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)) + (255,)
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle((16, 16, SIZE - 16, SIZE - 16), radius=112, fill=255)
    img.paste(grad, (0, 0), mask)

    d = ImageDraw.Draw(img)
    # White page with a folded corner.
    x0, y0, x1, y1, fold = 140, 96, 372, 404, 72
    d.polygon([(x0, y0), (x1 - fold, y0), (x1, y0 + fold), (x1, y1), (x0, y1)], fill="white")
    d.polygon([(x1 - fold, y0), (x1 - fold, y0 + fold), (x1, y0 + fold)], fill=(199, 210, 254))
    # Text lines.
    for i, w in enumerate((150, 120, 150)):
        y = 300 + i * 30
        d.rounded_rectangle((x0 + 40, y, x0 + 40 + w, y + 12), radius=6, fill=(199, 210, 254))
    # "PDF" label.
    font = load_font(84)
    d.text(((x0 + x1) / 2, 222), "PDF", font=font, fill=(79, 70, 229), anchor="mm")
    return img


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icon = make()
    icon.save(OUT / "icon.png")
    icon.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Wrote", OUT / "icon.png", "and icon.ico")
