"""Generate pdf_utility/assets/icon.png and icon.ico.  Run: python tools/make_icon.py

The icon is a bold white "P" monogram whose top-right corner is folded like a
page, on an indigo -> violet rounded square. Everything is drawn at 4x and
downscaled so the edges are anti-aliased.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "pdf_utility" / "assets"
SIZE = 512
SS = 4  # supersampling factor
INDIGO, VIOLET, FOLD = (79, 70, 229), (147, 51, 234), (199, 210, 254)


def gradient(size: int) -> Image.Image:
    """Diagonal indigo -> violet gradient."""
    grad = Image.new("RGB", (SIZE, SIZE))
    px = grad.load()
    for y in range(SIZE):
        for x in range(SIZE):
            t = (x + y) / (2 * SIZE)
            px[x, y] = tuple(int(INDIGO[i] + (VIOLET[i] - INDIGO[i]) * t) for i in range(3))
    return grad.resize((size, size), Image.BICUBIC)


def monogram_mask(size: int, dx: int = -4) -> tuple[Image.Image, Image.Image]:
    """Masks (in 512-unit coordinates scaled to ``size``) for the P and its folded corner."""
    s = size / SIZE

    def p(*pts):
        return [((x + dx) * s, y * s) for x, y in pts]

    def box(x0, y0, x1, y1):
        return ((x0 + dx) * s, y0 * s, (x1 + dx) * s, y1 * s)

    letter = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(letter)
    # Stem, rounded only at the bottom.
    d.rounded_rectangle(box(160, 100, 232, 412), radius=24 * s, fill=255,
                        corners=(False, False, True, True))
    # Bowl: square top-left, diagonal fold at top-right, round bottom-right.
    d.polygon(p((160, 100), (304, 100), (360, 156), (360, 220), (280, 220), (280, 300), (160, 300)), fill=255)
    d.pieslice(box(200, 140, 360, 300), 0, 90, fill=255)
    # Counter (the hole in the bowl).
    d.rectangle(box(232, 160, 260, 240), fill=0)
    d.pieslice(box(220, 160, 300, 240), -90, 90, fill=0)
    # Cut the folded triangle out of the letter; it is drawn separately in a tint.
    fold = Image.new("L", (size, size), 0)
    ImageDraw.Draw(fold).polygon(p((304, 100), (304, 156), (360, 156)), fill=255)
    return letter, fold


def make() -> Image.Image:
    big = SIZE * SS
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))

    # Background: gradient masked to a rounded square.
    bg_mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(bg_mask).rounded_rectangle((16 * SS, 16 * SS, big - 16 * SS, big - 16 * SS),
                                              radius=112 * SS, fill=255)
    img.paste(gradient(big), (0, 0), bg_mask)

    letter, fold = monogram_mask(big)

    # Soft shadow under the monogram, kept inside the rounded square.
    shadow = Image.new("L", (big, big), 0)
    shadow.paste(letter, (0, 10 * SS))
    shadow = shadow.filter(ImageFilter.GaussianBlur(14 * SS)).point(lambda v: v * 0.35)
    shadow = Image.composite(shadow, Image.new("L", (big, big), 0), bg_mask)
    img.paste((30, 20, 90, 255), (0, 0), shadow)

    img.paste((255, 255, 255, 255), (0, 0), letter)
    img.paste(FOLD + (255,), (0, 0), fold)
    return img.resize((SIZE, SIZE), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icon = make()
    icon.save(OUT / "icon.png")
    icon.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Wrote", OUT / "icon.png", "and icon.ico")
