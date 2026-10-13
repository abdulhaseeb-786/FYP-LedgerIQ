"""Draw the ledger plate used as a backdrop on the display screens.

There is no photograph to use here. The product has no building and no object;
what it is *about* is a ruled page with figures on it, so that is drawn rather
than sourced — which also means the asset carries no licence, no attribution
and no risk of a stock image turning up on a competitor's site.

The output is deliberately unreadable. It is a texture of rules and figure
blocks at low key, not a screenshot: anything legible behind an interface
competes with the interface.

    python scripts/make-plate.py
"""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "src" / "assets"

# Drawn large and reduced, so the rules stay crisp rather than aliasing into
# grey mush at the size they are actually shown.
W, H = 2200, 3000
PAPER = (238, 233, 222)
RULE = (206, 197, 180)
INK = (52, 46, 36)
RED = (150, 60, 48)


def page() -> Image.Image:
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    rng = random.Random(20250905)  # fixed, so the asset is reproducible

    left, right, top = 190, W - 190, 260
    row = 78

    # The heading block, then the ruled body.
    d.rectangle([left, 150, left + 900, 178], fill=INK)
    d.rectangle([left, 196, left + 620, 212], fill=(120, 112, 98))
    d.line([left, top - 26, right, top - 26], fill=INK, width=4)

    # Column rules: code, account, debit, credit.
    for x in (left + 190, right - 700, right - 340):
        d.line([x, top - 26, x, H - 220], fill=RULE, width=2)

    y = top
    while y < H - 240:
        d.line([left, y + row - 22, right, y + row - 22], fill=RULE, width=1)

        # Account code, then a title of varying length, then figures in the
        # two money columns -- the shape of a trial balance, not its content.
        d.rectangle([left + 20, y, left + 140, y + 20], fill=(140, 132, 118))
        title = rng.randint(260, 640)
        d.rectangle([left + 220, y, left + 220 + title, y + 22], fill=INK)

        for col_right in (right - 380, right - 30):
            if rng.random() < 0.62:
                fig = rng.randint(120, 250)
                d.rectangle([col_right - fig, y + 2, col_right, y + 20], fill=INK)

        y += row

    # One figure ringed in a reviewer's pen. The whole product in one mark.
    ring_y = top + row * 7
    d.rounded_rectangle(
        [right - 640, ring_y - 8, right - 380, ring_y + 30], radius=6, outline=RED, width=6
    )

    # Carried forward, double-ruled.
    d.line([left, H - 236, right, H - 236], fill=INK, width=3)
    d.line([left, H - 226, right, H - 226], fill=INK, width=3)
    return im


def treat(im: Image.Image, *, brightness: float, blur: float, size: tuple[int, int]) -> Image.Image:
    """Take the page down to a texture: rotated, blurred, and very dark."""
    im = im.rotate(-1.6, resample=Image.BICUBIC, expand=False, fillcolor=PAPER)
    im = im.filter(ImageFilter.GaussianBlur(blur))
    im = im.resize(size, Image.LANCZOS)

    # Multiply toward the instrument ground rather than simply dimming: a
    # dimmed warm paper goes muddy brown, where a multiply keeps the basalt of
    # the surface it will sit on. This value is `--ink-100` in the dark theme.
    ground = Image.new("RGB", size, (7, 9, 11))
    return Image.blend(ground, im, brightness)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    base = page()

    tall = treat(base, brightness=0.16, blur=2.2, size=(1100, 1500))
    tall.save(OUT / "ledger-plate.webp", "WEBP", quality=78, method=6)

    wide = treat(base.crop((0, 400, W, 1900)), brightness=0.10, blur=5.0, size=(1600, 780))
    wide.save(OUT / "ledger-wide.webp", "WEBP", quality=72, method=6)

    for name in ("ledger-plate.webp", "ledger-wide.webp"):
        kb = (OUT / name).stat().st_size // 1024
        print(f"  {name:20} {kb:>4} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
