"""scripts/same_answer.py with made-up answers: the real maths checker on typed lines, and a stand-in for the photos."""
from dataclasses import replace
from fractions import Fraction

import pytest
from PIL import ImageFont

from karma.automark import MathsMarker
from scripts import same_answer
from scripts.same_answer import LOOKS, QUESTIONS, check, draw, png, request

FACE = "made-up"


@pytest.fixture(autouse=True)
def any_font(monkeypatch):
    """The handwriting fonts are not installed everywhere, so draw with Pillow's own."""
    faces = {size: ImageFont.load_default(size) for size in (46, 64)}      # made first: they use `truetype` too
    monkeypatch.setattr(same_answer.ImageFont, "truetype", lambda name, size: faces[size])


def typed(q, lines):
    return MathsMarker().mark(replace(request(q, b"x"), answer_image=None, answer_text="\n".join(lines)))


@pytest.mark.parametrize("q", QUESTIONS, ids=lambda q: q.name)
def test_the_way_an_answer_is_written_never_changes_its_marks(q):
    assert typed(q, q.right).marks == sum(Fraction(m) for m, _ in q.steps)
    for lines in q.other:
        assert same_answer.verdict(True, typed(q, lines)) != "bad"
    assert typed(q, q.wrong).route == "teacher"


class Stand:
    """Marks by a rule on the image. It gets a request and says full marks or teacher."""
    lines_read = ()

    def __init__(self, rule):
        self.rule = rule

    def mark(self, req):
        full = self.rule(req.answer_image)
        return MathsMarker().mark(replace(req, answer_image=None, answer_text="\n".join(QUESTIONS[0].right if full else "?")))


def images(lines):
    return {png(change(draw(lines, FACE))) for change in LOOKS.values()}


def test_a_marked_wrong_answer_and_a_referred_right_one_are_counted_and_shown():
    q, shown = QUESTIONS[0], []
    good = images(q.right)
    counts = check([q], [FACE], lambda: Stand(good.__contains__), shown.append)
    assert counts["right", "marked"] == len(LOOKS) and counts["wrong", "teacher"] == len(LOOKS)
    assert counts["right", "teacher"] == len(q.other) + 2 and not counts["wrong", "bad"]
    blurred = png(LOOKS["blurred"](draw(q.wrong, FACE)))
    counts = check([q], [FACE], lambda: Stand(lambda image: image in good | {blurred}), shown.append)
    assert counts["wrong", "bad"] == 1 and any(line.startswith("BAD") and "wrong answer, made-up, blurred" in line for line in shown)


def test_the_same_photo_marked_differently_is_reported():
    turns = iter(range(10_000))
    counts = check(QUESTIONS[:1], [FACE], lambda: Stand(lambda image: next(turns) % 2 == 0), lambda line: None)
    assert counts["repeat", "bad"] == 1


def test_the_short_run_still_uses_every_look_and_font(monkeypatch):
    seen = []
    monkeypatch.setattr(same_answer, "variants", lambda q, faces, looks, others: seen.append((looks, others)) or [])
    faces = ["a", "b", "c", "d"]
    check(QUESTIONS, faces, lambda: Stand(lambda image: True), lambda line: None)
    assert sorted(look for looks, _ in seen for look in looks) == sorted(LOOKS)
    assert sorted(font for _, others in seen for font in others) == faces[1:]
    seen.clear()
    check(QUESTIONS, faces, lambda: Stand(lambda image: True), lambda line: None, full=True)
    assert all(looks == list(LOOKS) and others == faces[1:] for looks, others in seen)


def test_an_unknown_question_prints_the_help(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["same_answer.py", "nonsense"])
    assert same_answer.main() == 2 and "--full" in capsys.readouterr().out
