"""Question numbers left of the red margin line. Drawn pages and made-up text only."""
from types import SimpleNamespace

import numpy as np
import pytest

from karma_web import sheet_margin as margin
from karma_web.sheet_tester import SheetTester


def page(red=True, slant=0):
    rgb = np.full((1000, 800, 3), 255, np.uint8)
    for y in range(1000):
        x = 160 + slant * y // 1000
        if red:
            rgb[y, x:x + 3] = (190, 60, 90)
    rgb[300:320, 40:100] = 20                               # writing left of the line
    rgb[300:320, 300:500] = 20                              # and right of it
    return rgb


def line(text, y, x=0.3, w=0.3, h=0.03):
    return {"kind": "line", "id": f"t{y}", "text": text, "box": [x, y, w, h], "confidence": 0.9}


def answer(y, h, i=1):
    return {"kind": "answer", "id": f"1-a{i}", "box": [0.02, y, 0.9, h], "confidence": 0.9, "question": None, "question_from": None, "suggestion": None}


def test_the_red_line_is_found_also_on_a_slanted_page_and_only_when_it_is_there():
    assert abs(np.median(margin.line_of(page())) - 161) <= 4
    slanted = margin.line_of(page(slant=16))
    assert slanted[-1] > slanted[0]
    assert margin.line_of(page(red=False)) is None


def test_the_strip_keeps_only_what_stands_left_of_the_line():
    rgb = page()
    strip = margin.strip_of(rgb, margin.line_of(rgb))
    assert strip.shape[1] < 200 and (strip[180:200, 40:100] == 20).all() and (strip[:, 157:] == 255).all()


@pytest.mark.parametrize("text, best", [
    ("Ans 2.", 2), ("An814.", 14), ("An&7.", 7), ("An8.6.", 6), ("m819.", 19), ("Ansll.", 11), ("Ansl1.", 11), ("①6.", 6), ("015.", 15),
    ("Q23.", 23), ("Aus 25.", 25), ("Ans20", 20), ("f15", 15), ("38.", 38)])
def test_a_label_gives_its_number_although_the_s_was_read_as_a_digit(text, best):
    found = margin.numbers(text)
    assert max(found, key=found.get) == best


@pytest.mark.parametrize("text", ["(i)", "(1)", "OR", "2x=4", "7 cm", "", "✓"])
def test_parts_and_working_are_no_question_numbers(text):
    assert margin.numbers(text) == {}


def test_an_unclear_label_offers_both_readings():
    assert {9, 29} <= set(margin.numbers("An29."))


def test_a_box_with_two_answers_is_cut_at_the_number_and_a_section_line_is_a_heading():
    lines = [line("(D) first", 0.21), line("SECTION B.", 0.4), line("Proof", 0.5)]
    out = margin.cut([answer(0.15, 0.8)], [(0.22, 20), (0.51, 21)], lines, 1, True)
    assert [(b["kind"], b.get("own")) for b in out] == [("answer", 20), ("heading", None), ("answer", 21)]
    assert out[0]["box"][1] + out[0]["box"][3] <= 0.41 and out[2]["box"][1] >= 0.43


def test_a_box_that_holds_only_a_section_line_is_no_answer():
    assert [b["kind"] for b in margin.cut([answer(0.1, 0.06)], [], [line("SECTION A", 0.11)], 1, False)] == ["heading"]
    assert not margin.SECTION.match("second") and not margin.SECTION.match("secB")


def number(text, y):
    return {"kind": "number", "id": f"n{y}", "text": text, "texts": [text], "box": [0.03, y, 0.1, 0.03], "confidence": 0.9, "question": None}


def test_answers_follow_the_margin_numbers_across_pages_and_what_is_missing_is_said():
    rule = np.full(8, 0.2)
    pages = [SimpleNamespace(page_no=1, boxes=[answer(0.2, 0.7), number("An829.", 0.2), line("x = 1", 0.2), line("30 pens", 0.6)]),
             SimpleNamespace(page_no=2, boxes=[answer(0.12, 0.8), number("An830.", 0.5), line("so x = 2", 0.15), line("y = 3", 0.5)])]
    sheet = SimpleNamespace(pages=pages, problems=[])
    SheetTester._number_maths(sheet, {28: "3", 29: "3", 30: "3"}, {1: rule, 2: rule})
    got = [(p.page_no, b["question"], b["question_from"]) for p in pages for b in p.boxes if b["kind"] == "answer"]
    assert got == [(1, "Q29", "read"), (2, "Q29", "order"), (2, "Q30", "read")]
    assert [b["question"] for p in pages for b in p.boxes if b["kind"] == "number"] == ["Q29", "Q30"]
    assert any("28" in t and "unanswered" in t for t in sheet.problems)
