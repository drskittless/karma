"""Synthetic demo material: no real student data. Used by scripts/seed_demo.py and the API tests.

* question paper and marking scheme: born-digital PDFs (text layer) written from the Q21/Q22 fixture
* answer booklet: pages typed in Windows handwriting-style fonts (or the default font elsewhere) - NOT real
  handwriting; page 3 is left blank on purpose so the blank-page confirmation is exercised.
"""
from __future__ import annotations

import io
import random

from PIL import Image, ImageDraw, ImageFont

from karma.fixtures import q21a
from karma_web import pdfs, schemes_io

QUESTION_PAPER = [[
    "SYNTHETIC QUESTION PAPER - development only (no real candidates)",
    "Class X Mathematics (Standard) - sample set X-MATHS-STD-041-SQP-2025-26",
    "Section B",
    "21. (A) Find the sum of the last ten terms of the AP 8, 10, 12, ..., 126.   [2]",
    "OR",
    "    (B) Find the middle term of the AP 6, 13, 20, ..., 230.               [2]",
    "22. Solve: A + B = 90 and A - B = 30.                                       [2]",
]]

SCHEME_PDF = [[
    "SYNTHETIC MARKING SCHEME - development only",
    "21. (A) n = 60, a = 8, d = 2; t60 = 8 + 59(2) = 126  (1/2)",
    "    t51 = 108  (1/2)",
    "    sum = 10/2 (108 + 126) = 1170  (1)",
    "    OR (B) 230 = 6 + (n-1)7 gives n = 33  (1); middle term t17 = 118  (1)",
    "22. A + B = 90 and A - B = 30  (1); A = 60, B = 30  (1)",
]]

ANSWERS = {
    1: ["Q21 (A)", "Here n = 60, a = 8 and d = 2", "t60 = 8 + 59 x 2 = 126", "t51 = 8 + 50 x 2 = 108"],
    2: ["Sum of last ten terms = 10/2 (108 + 126) = 1170", "", "Q22", "A + B = 90 and A - B = 30",
        "so 2A = 120, A = 60, B = 30"],
    3: [],                                                       # blank page
    4: ["(rough work)"],
}


def scheme_doc(version: str = "v1") -> dict:
    s = q21a.scheme(signed=False, version=version)
    return schemes_io.from_core(s, {"Q21": {"section": "B", "title": "AP: sum of last ten terms OR middle term"},
                                    "Q22": {"section": "B", "title": "Linear equations in two variables"}})


def _font(size: int):
    for name in ("C:/Windows/Fonts/segoepr.ttf", "C:/Windows/Fonts/Inkfree.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def booklet_pdf(booklet_id: str, pages: int = 4, seed: int = 0) -> bytes:
    rnd = random.Random(seed)
    font, small = _font(40), _font(22)
    imgs = []
    for n in range(1, pages + 1):
        img = Image.new("RGB", (1240, 1754), (250, 250, 246))   # A4 at 150 dpi
        d = ImageDraw.Draw(img)
        d.text((60, 40), f"{booklet_id}  page {n}  [synthetic]", font=small, fill=(120, 120, 120))
        for y in range(180, 1720, 70):
            d.line([(60, y), (1180, y)], fill=(190, 208, 232), width=2)
        y = 130
        for line in ANSWERS.get(n, []):
            d.text((90 + rnd.randint(-6, 12), y + rnd.randint(-3, 3)), line, font=font, fill=(25, 35, 110))
            y += 140
        imgs.append(img)
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:], resolution=150)
    return buf.getvalue()


def question_paper_pdf() -> bytes:
    return pdfs.simple_text_pdf(QUESTION_PAPER)


def scheme_pdf() -> bytes:
    return pdfs.simple_text_pdf(SCHEME_PDF)
