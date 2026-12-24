"""Marking points of a Maths scheme looked for in the student's lines. Made-up text only."""
import pytest

from karma_web import sheet_marking, sheet_steps


def rows(*texts):
    return [{"page_no": 1, "box": [0.1, 0.1 + i / 20, 0.4, 0.03], "text": t, "confidence": 0.9} for i, t in enumerate(texts)]


def states(scheme, *lines, given=""):
    return [p["state"] for p in sheet_steps.check([{"description": s, "marks": "1"} for s in scheme],
                                                  [r | {"texts": [r["text"]]} for r in rows(*lines)], given)]


@pytest.mark.parametrize("scheme, line, state", [
    ("A + B = 45°", "B + A = 45°", "found"), ("2x = y", "2x - y = 0", "found"), ("x + y = 90", "x + y = 80", "missing"),
    ("x + y = 90", "y = 90 - x", "found"), ("AB = 8 × 2 = 16 cm", "so PQ = 8 + 8 = 16 cm", "found"),
    ("Solving to get x = 3, y = 4", "x = 3", "missing"), ("AP = AS", "AP = AS", "teacher"), ("ABCD is a square", "ABCD is a square", "teacher"),
    ("a = 10, d = 10 S 11 11 = [20 + 10 × 10]", "a = 10, d = 10", "teacher"),
    ("Equations are 2x²+2√6 x+3=0", "x + 3 = 0", "teacher"),
    ("x = 5 because the opposite angles of any cyclic quadrilateral add to two right angles", "x = 5", "teacher")])
def test_a_point_is_found_only_when_all_of_it_can_be_compared(scheme, line, state):
    assert states([scheme], line) == [state]


def test_what_the_question_already_says_earns_nothing():
    assert states(["x + y = 10"], "x + y = 10", given="Two numbers with x + y = 10 are given") == ["teacher"]


def question(*options, marks="3", finals=()):
    return {"id": "Q30", "marks": marks, "text": "", "expected": "", "edited": False, "finals": list(finals),
            "options": [[{"description": d, "marks": "1", "expected": ""} for d in o] for o in options]}


def test_working_earns_its_points_although_the_final_answer_is_wrong():
    q = question(["x + y = 90", "2x = y", "Solving to get x = 30, y = 60"], finals=["x = 30, y = 60"])
    found = sheet_marking.suggest(q, None, "maths", None, rows("x + y = 90", "2x - y = 0", "x = 20, y = 60"))
    assert (found["marks"], found["partial"], [p["state"] for p in found["points"]]) == ("2", True, ["found", "found", "missing"])
    assert "teacher checks" in found["reason"]


def test_full_marks_name_the_points_that_were_not_confirmed():
    q = question(["x + y = 90", "2x = y", "Solving to get x = 30, y = 60"], finals=["x = 30, y = 60"])
    found = sheet_marking.suggest(q, None, "maths", None, rows("x + y = 90", "x = 30, y = 60"))
    assert found["marks"] == "3" and "point 2" in found["reason"]


def test_nothing_seen_is_for_the_teacher_and_an_or_question_uses_the_choice_that_was_answered():
    q = question(["x + y = 90", "2x = y", "x = 30"], ["a + b = 7", "a - b = 1", "a = 4"])
    assert sheet_marking.suggest(q, None, "maths", None, rows("I do not know"))["marks"] is None
    found = sheet_marking.suggest(q, None, "maths", None, rows("a + b = 7", "a - b = 1", "2a = 9"))
    assert found["marks"] == "2" and found["points"][0]["text"] == "a + b = 7"
