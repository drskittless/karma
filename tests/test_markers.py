"""Question-number reading on CBSE answer sheets. Line texts and boxes copied from a real reading of pages 23-24
(only the printed labels, numbers and one maths line; no student identity)."""
from __future__ import annotations

from types import SimpleNamespace as NS

from karma_web.processing import answer_areas, find_markers

LABEL_ODD = [{"text": "Space for writing", "box": [0.132, 0.097, 0.075, 0.022]},
             {"text": "Question Number", "box": [0.131, 0.114, 0.077, 0.016]}]
LABEL_EVEN = [{"text": "Space for writing", "box": [0.024, 0.1, 0.076, 0.022]},
              {"text": "Question Number", "box": [0.023, 0.118, 0.079, 0.018]}]
P23 = LABEL_ODD + [{"text": "23", "box": [0.94, 0.063, 0.026, 0.031]},
                   {"text": "An830.", "box": [0.132, 0.143, 0.082, 0.043], "confidence": 0.88},
                   {"text": "eq①=x-2y+4=0", "box": [0.221, 0.142, 0.287, 0.042]},
                   {"text": "92", "box": [0.25, 0.39, 0.03, 0.03]}]
P24 = LABEL_EVEN + [{"text": "24", "box": [0.048, 0.064, 0.027, 0.035]},
                    {"text": "from eg②", "box": [0.121, 0.139, 0.141, 0.051]},
                    {"text": "y=2x-4", "box": [0.127, 0.229, 0.116, 0.049]}]


def test_ans_prefix_read_and_printed_page_number_ignored():
    assert [m["number"] for m in find_markers(P23, 23)] == [30]          # "An830." = "Ans30."; "92" outside column
    assert find_markers(P24, 24) == []                                    # "24" is the page number, not Q24
    for text in ("Ans 30", "Ans.30", "Q30", "Question No. 30", "30.", "30)"):
        assert [m["number"] for m in find_markers(LABEL_ODD + [{"text": text, "box": [0.135, 0.3, 0.05, 0.03]}], 5)] == [30]


def test_page_without_number_continues_previous_question():
    pages = [NS(page_no=23, revision=1), NS(page_no=24, revision=1)]
    views = {(23, 1): NS(markers=find_markers(P23, 23), lines=P23), (24, 1): NS(markers=find_markers(P24, 24), lines=P24)}
    areas = answer_areas(pages, views, {"Q30"})
    assert [(a["page_no"], a["question_id"], a["continued"]) for a in areas] == [(23, "Q30", False), (24, "Q30", True)]
    assert any(ln["text"] == "y=2x-4" for ln in areas[1]["lines"])


def test_bare_numbers_ignored_when_the_student_labels_answers():
    lab = lambda txt, y: {"text": txt, "box": [0.135, y, 0.05, 0.03]}     # noqa: E731
    pages = [NS(page_no=n, revision=1) for n in (3, 4)]
    p3 = LABEL_ODD + [lab("Ans3.", 0.2), lab("An84.", 0.4), lab("Ans5.", 0.6), lab("y=1", 0.7)]
    p4 = LABEL_ODD + [lab("6", 0.3), lab("x=2", 0.5)]
    views = {(3, 1): NS(markers=find_markers(p3, 3), lines=p3), (4, 1): NS(markers=find_markers(p4, 4), lines=p4)}
    areas = answer_areas(pages, views, {"Q3", "Q4", "Q5", "Q6"})
    assert [(a["page_no"], a["question_id"], a["continued"]) for a in areas] == [
        (3, "Q3", False), (3, "Q4", False), (3, "Q5", False), (4, "Q5", True)]


def test_question_outside_the_scheme_still_ends_the_previous_answer():
    pages = [NS(page_no=23, revision=1), NS(page_no=24, revision=1)]
    views = {(23, 1): NS(markers=find_markers(P23, 23), lines=P23), (24, 1): NS(markers=find_markers(P24, 24), lines=P24)}
    assert answer_areas(pages, views, {"Q27"}) == []          # Q30 is not in the scheme: nothing becomes Q27
