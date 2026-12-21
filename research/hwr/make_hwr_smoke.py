"""Make font-rendered 'handwriting-style' pages for a pipeline smoke test of the handwriting benchmark.

These are NOT real handwriting: Windows script fonts (Ink Free, Segoe Print, Segoe Script) with small jitter.
They prove the detector -> recogniser -> CER pipeline runs; they say nothing about accuracy on student scripts.
Usage: python -m research.hwr.make_hwr_smoke [out dir]  (default <KARMA_DATA_DIR>/hwr_smoke)
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from karma import paths

LINES = [
    "Q21 (A) Here n = 60, a = 8 and d = 2",
    "t60 = 8 + 59 x 2 = 126",
    "t51 = 8 + 50 x 2 = 108",
    "Sum of last ten terms = 10/2 (108 + 126) = 1170",
    "Q5 When water is heated its molecules gain energy",
    "and escape into the air faster, so it evaporates sooner.",
]
FONTS = {"inkfree": "Inkfree.ttf", "segoe_print": "segoepr.ttf", "segoe_script": "segoesc.ttf"}


def page(font_file: str, seed: int) -> Image.Image:
    rnd = random.Random(seed)
    img = Image.new("RGB", (1654, 2339), (250, 250, 246))          # A4 at 200 dpi, off-white paper
    d = ImageDraw.Draw(img)
    for y in range(260, 2300, 90):                                  # ruled lines like an answer booklet
        d.line([(120, y), (1534, y)], fill=(185, 205, 230), width=2)
    font = ImageFont.truetype(f"C:/Windows/Fonts/{font_file}", 46)
    y = 200
    for ln in LINES:
        x = 150 + rnd.randint(-10, 20)
        for word in ln.split(" "):
            d.text((x, y + rnd.randint(-4, 4)), word, font=font, fill=(25, 35, 110))   # blue-black ink
            x += d.textlength(word + " ", font=font) + rnd.randint(-3, 6)
        y += 180
    return img.rotate(rnd.uniform(-0.8, 0.8), fillcolor=(250, 250, 246))


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else str(paths.data_dir() / "hwr_smoke"))
    out.mkdir(parents=True, exist_ok=True)
    for i, (name, f) in enumerate(FONTS.items()):
        page(f, i).save(out / f"smoke_{name}.png")
        (out / f"smoke_{name}.txt").write_text("\n".join(LINES) + "\n", encoding="utf-8")
    print(f"wrote {len(FONTS)} font-rendered smoke pages to {out}")


if __name__ == "__main__":
    main()
