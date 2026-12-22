import os
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from karma.automark import CHOICE_THRESHOLD, ChoiceMarker, LineReading
from karma.contracts.marking import MarkRequest, SchemeStep, validate_result


def req(accepted=("B", "45°"), *, kind="mcq", subject="maths", marks=1, **kw):
    kw.setdefault("answer_text", "(b)")
    return MarkRequest("q1", subject, "Pick one.", Fraction(1), (SchemeStep("s1", "key", Fraction(marks), kind, accepted),), **kw)


def mark(request, reader=None):
    result = ChoiceMarker(reader).mark(request)
    validate_result(request, result)
    if result.route == "teacher":
        assert result.marks is None
    return result


class Reader:
    name = "fake"

    def __init__(self, *lines):
        self.lines = [LineReading(t, c, None, (0., 0., .5, .5), False) for t, c in lines]

    def read(self, image):
        return self.lines


@pytest.mark.parametrize("text", [
    "B", "b", "(b)", "b)", "b.", "3. (b)", "3 (B)", "3) b", "3. B", "Ans (b)", "Ans: B", "Answer: b", "Option (b)",
    "Ans. 17. (b)", "°（B)", "。（B)", "(5.(B)", "(.B)", "(B)45°", "(b) 45 °", "B. 45°", "17.\n(B)", "(B)\n45°", "(b)\n(b)", "An83\n(B)", "An817.(B) 45°"])
def test_one_clear_correct_letter_gets_full_marks(text):
    result = mark(req(answer_text=text))
    assert result.route == "auto" and result.marks == 1


@pytest.mark.parametrize("text", [
    "P(B) = 1/2", "Answer: b triangle", "not (b)", "(b) is wrong", "2b", "b = 5", "b + 2", "(a) (b)", "(a)\n(b)", "a or b",
    "()", "(6)", "8", "45°", "(b) 60°", "(b)\n60°", "(b)\nnot", "(b)\n()", "L.(b)", "(b)(c)", "Ans", "3.", "bb", "(e)",
    "~(b)", "-(b)", "1.5 (b)", "≠ (b)", "(a)", "C", "Ans: d", r"\text{(b)}", "b" * 500,
    "(b)\n60.", "(b) 45°\n60.", "(b)\n(6)", "(b)\n(8)", "(6)\n(b)", "(b)\nand12.", "(b)\nany3", "and12.(b)", "(b) /",
    "(b) ()", "(b) °", "(b)/", "2-b", "12 - b", "5 - (b)", "(b) 4/5"])
def test_everything_else_goes_to_the_teacher(text):
    assert mark(req(answer_text=text)).route == "teacher"


def test_wrong_letter_is_referred_with_both_letters_named():
    result = mark(req(answer_text="(c)"))
    assert "(C)" in result.reason and "(B)" in result.reason


def test_fraction_value_split_over_two_lines_is_recognised():
    assert mark(req(("C", "3/7"), answer_text="9.(C)\n3\n7")).route == "auto"
    assert mark(req(("D", "1/12"), answer_text="8. (D)\n1\n12.")).route == "auto"
    assert mark(req(("C", "3/7"), answer_text="9.(C)\n3\n8")).route == "teacher"
    assert mark(req(("C", "-3"), answer_text="(C) 3")).route == "teacher"


@pytest.mark.parametrize("key,text", [(("D", "1/12"), "(d) 11/2"), (("D", "1/12"), "(d) 112"), (("C", "3/7"), "(c) 37"),
                                      (("C", "37"), "(c)\n3\n7")])
def test_a_different_fraction_is_not_the_option_value(key, text):
    assert mark(req(key, answer_text=text)).route == "teacher"


@pytest.mark.parametrize("box", [(0, 0, 2, 2), (-1, 0, 1, 1), (.5, .5, .1, .1), (0, 0, 1), "box", 5, (0, 0, 1, float("nan"))])
def test_unusable_reader_boxes_are_dropped(box):
    for text in ("(b)", "(c)"):
        reader = Reader()
        reader.lines = [LineReading(text, .9, None, box, False)]
        assert mark(req(answer_text=None, answer_image=b"x"), reader).steps[0].box is None


@pytest.mark.parametrize("text", [None, 5, b"(b)"])
def test_reader_text_that_is_not_a_string_is_referred(text):
    assert mark(req(answer_text=None, answer_image=b"x"), Reader((text, .9))).route == "teacher"


def test_one_weak_character_is_enough_to_refer():
    reader = Reader()
    reader.lines = [LineReading("(b)", .69, .1, None, False)]
    assert mark(req(answer_text=None, answer_image=b"x"), reader).route == "teacher"


def test_option_value_is_only_accepted_when_the_scheme_lists_it():
    assert mark(req(("B",), answer_text="(b) 45°")).route == "teacher"


@pytest.mark.parametrize("request_", [
    req(or_group="q1"), req(subject="english"), req(kind="exact"), req(marks=2), req(()), req(("45",)), req(("AB",)),
    req(answer_text="  "), req(answer_text=None), req(answer_text=None, answer_image=b"x")])
def test_unmarkable_requests_go_to_the_teacher(request_):
    if request_.steps[0].marks == 2:
        assert ChoiceMarker().mark(request_).route == "teacher"
    else:
        assert mark(request_).route == "teacher"


def test_threshold_applies_to_the_weakest_letter_line():
    image = req(answer_text=None, answer_image=b"x")
    assert mark(image, Reader(("(B)", CHOICE_THRESHOLD))).route == "auto"
    assert mark(image, Reader(("(B)", CHOICE_THRESHOLD - .01))).route == "teacher"
    assert mark(image, Reader(("(B)", .9), ("(B)", .3))).route == "teacher"
    assert mark(image, Reader(("(B)", float("nan")))).route == "teacher"


def test_unread_ink_beside_the_letter_is_referred():
    image = req(answer_text=None, answer_image=b"x")
    assert mark(image, Reader(("(B)", .9), ("", 0.0))).route == "teacher"
    assert mark(image, Reader()).route == "teacher"


def test_reader_failure_is_referred():
    class Broken:
        def read(self, image):
            raise RuntimeError("private detail")

    result = mark(req(answer_text=None, answer_image=b"x"), Broken())
    assert result.route == "teacher" and "private" not in result.reason


def test_choice_marker_passes_the_marking_contract():
    env = {**os.environ, "KARMA_CONTRACT_SERVICE_FACTORY": "karma.automark.choice:ChoiceMarker"}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/contracts"],
                          cwd=Path(__file__).resolve().parents[2], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
