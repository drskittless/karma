"""Write one made-up answer in many ways, mark each one, and check that the marks do not depend on how it looks.

    python scripts/same_answer.py [--full] [question ...]

Every question has a right answer and a wrong one, drawn in handwriting-style fonts and then blurred, tilted, faded and
so on. A right answer must get full marks or go to a teacher. A wrong answer must never get marks. Uses the real reading
models on this computer and saves nothing. The default run shares the looks and fonts between the questions; `--full`
tries all of them on every question. The default takes about three minutes. Name questions to run only those.
Fonts are not real handwriting: passing here does not measure accuracy on students' answers.
"""
from __future__ import annotations

import io
import random
import sys
from collections import Counter
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont   # noqa: E402

from karma.contracts import MarkRequest, SchemeStep, validate_result                 # noqa: E402

FONTS = ("segoepr.ttf", "Inkfree.ttf", "comic.ttf", "BRADHITC.TTF")                   # used when installed
INK, PAPER = (25, 35, 95), (255, 255, 255)


@dataclass(frozen=True)
class Question:
    name: str
    steps: tuple[tuple[str, tuple[str, ...]], ...]      # (marks, accepted values)
    right: tuple[str, ...]
    wrong: tuple[str, ...]
    other: tuple[tuple[str, ...], ...] = ()             # the right answer in other words, steps or order


QUESTIONS = (
    Question("equation", (("2", ("18",)),), ("x + 7 = 25", "x = 25 - 7", "x = 18"), ("x + 7 = 25", "x = 28"),
             (("x = 18",), ("x=18",), ("18 = x",), ("x + 7 = 25", "x = 18"))),
    Question("fractions", (("2", ("19/12",)),), ("= 9/12 + 10/12", "= 19/12"), ("= 9/12 + 10/12", "= 17/12"),
             (("19/12",), ("= 19 / 12",), ("= 38/24", "= 19/12"))),
    Question("area", (("2", ("54 cm^2",)),), ("A = 9 × 6", "A = 54 cm²"), ("A = 9 × 6", "A = 45 cm²"),
             (("54 cm²",), ("A = 6 × 9", "A = 54 cm²"), ("= 54 cm²",))),
    Question("roots", (("1", ("2",)), ("1", ("3",))), ("(x - 2)(x - 3) = 0", "x = 2", "x = 3"),
             ("(x - 2)(x - 5) = 0", "x = 2", "x = 5"),
             (("(x - 3)(x - 2) = 0", "x = 3", "x = 2"), ("x = 2", "x = 3"), ("x = 3", "x = 2"))),
)


def fonts() -> list[str]:
    found = []
    for name in FONTS:
        try:
            ImageFont.truetype(name, 40)
            found.append(name)
        except OSError:
            continue
    return found


def draw(lines: tuple[str, ...], font: str, size: int = 46, gap: int = 95) -> Image.Image:
    face = ImageFont.truetype(font, size)
    width = max(900, *(int(face.getlength(line)) + 120 for line in lines))
    img = Image.new("RGB", (width, 70 + gap * len(lines)), PAPER)
    pen = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        pen.text((50, 35 + gap * i), line, font=face, fill=INK)
    return img


def _shadow(img: Image.Image) -> Image.Image:
    shade = Image.linear_gradient("L").resize(img.size).point(lambda v: 150 + v * 105 // 255)
    return ImageChops.multiply(img, Image.merge("RGB", (shade,) * 3))


def _specks(img: Image.Image) -> Image.Image:
    dice, out = random.Random(1), img.copy()            # the same specks every time
    for _ in range(img.width * img.height // 1500):
        out.putpixel((dice.randrange(img.width), dice.randrange(img.height)), (120, 120, 120))
    return out


def _small(img: Image.Image) -> Image.Image:
    return img.resize((img.width // 2, img.height // 2), Image.Resampling.BILINEAR)


LOOKS = {
    "clean": lambda img: img,
    "blurred": lambda img: img.filter(ImageFilter.GaussianBlur(2)),
    "very blurred": lambda img: img.filter(ImageFilter.GaussianBlur(3.5)),
    "tilted left": lambda img: img.rotate(3, Image.Resampling.BICUBIC, expand=True, fillcolor=PAPER),
    "tilted right": lambda img: img.rotate(-3, Image.Resampling.BICUBIC, expand=True, fillcolor=PAPER),
    "faint": lambda img: ImageEnhance.Contrast(img).enhance(0.35),
    "shadow": _shadow,
    "specks": _specks,
    "small photo": _small,
}


def png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def request(q: Question, image: bytes) -> MarkRequest:
    steps = tuple(SchemeStep(f"S{i}", "step", Fraction(marks), "maths_value", accepted)
                  for i, (marks, accepted) in enumerate(q.steps, 1))
    return MarkRequest(q.name, "maths", q.name, sum((s.marks for s in steps), Fraction(0)), steps, answer_image=image)


def variants(q: Question, faces: list[str], looks: list[str], others: list[str]):
    """(what changed, is the answer right, image): `looks` in the first font, `others` are fonts drawn clean."""
    drawn = [(faces[0], look) for look in looks] + [(font, "clean") for font in others]
    for font, look in drawn:
        for right, lines in ((True, q.right), (False, q.wrong)):
            yield f"{Path(font).stem}, {look}", right, png(LOOKS[look](draw(lines, font)))
    for lines in q.other:
        yield "written as " + " / ".join(lines), True, png(draw(lines, faces[0]))
    yield "lines close together", True, png(draw(q.right, faces[0], gap=70))
    yield "big writing", True, png(draw(q.right, faces[0], size=64, gap=120))


def verdict(right: bool, result) -> str:
    """`bad` is a mark that depends on the look: any mark for a wrong answer, or less than full marks for a right one."""
    if result.route == "teacher":
        return "teacher"
    return "marked" if right and result.marks == result.max_marks else "bad"


def check(questions, faces: list[str], make_service, out=print, full: bool = False) -> Counter:
    counts: Counter = Counter()
    every = 1 if full else len(questions)               # share the looks and fonts out, or give all to each question
    for i, q in enumerate(questions):
        looks, others = list(LOOKS)[i % every::every], faces[1:][i % every::every]
        for what, right, image in variants(q, faces, looks, others):
            req, service = request(q, image), make_service()
            result = service.mark(req)
            validate_result(req, result)
            kind = verdict(right, result)
            counts[("right" if right else "wrong", kind)] += 1
            if kind == "bad" or (right and kind == "teacher"):
                read = " | ".join(line.text for line in getattr(service, "lines_read", ()))
                out(f"{'BAD' if kind == 'bad' else 'teacher':8}{q.name:10} {'right' if right else 'wrong'} answer, {what}: "
                    f"{result.reason}; read {read}")
    for q in questions[:1]:
        first, again = (make_service().mark(request(q, png(draw(q.right, faces[0])))) for _ in range(2))
        if replace(first, timings_ms={}) != replace(again, timings_ms={}):
            counts[("repeat", "bad")] += 1
            out(f"BAD     {q.name:10} the same photo was marked differently the second time")
    out(f"\nRight answers: {counts['right', 'marked']} got full marks, {counts['right', 'teacher']} went to a teacher, "
        f"{counts['right', 'bad']} got the wrong marks\n"
        f"Wrong answers: {counts['wrong', 'teacher']} went to a teacher, {counts['wrong', 'bad']} got marks\n"
        f"Same photo marked differently: {counts['repeat', 'bad']}")
    return counts


def main() -> int:
    names = [a for a in sys.argv[1:] if a != "--full"]
    if set(names) - {q.name for q in QUESTIONS}:
        print(__doc__)
        return 2
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    faces = fonts()
    if not faces:
        print(f"None of the fonts {', '.join(FONTS)} is installed, so there is nothing to draw with.")
        return 2
    from karma_web.config import Settings
    from karma_web.marking_service import QuestionService
    settings = Settings()
    chosen = [q for q in QUESTIONS if not names or q.name in names]
    counts = check(chosen, faces, lambda: QuestionService(settings), full="--full" in sys.argv)
    return 1 if any(kind == "bad" for _, kind in counts) else 0


if __name__ == "__main__":
    sys.exit(main())
