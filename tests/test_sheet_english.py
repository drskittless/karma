"""English side of the Answer Sheet Tester: nested schemes, written labels, headings, short answers. Made-up text only."""
from fractions import Fraction

import pytest

from karma_web import scheme_english, sheet_english, sheet_labels, sheet_marking


def pieces(*rows):
    """(page, x, y, text[, marks]) -> the positioned text the scheme readers use."""
    out = []
    for page, x, y, text, *mark in rows:
        out.append((page, x, y, min(0.88, x + 0.01 * len(text)), y + 0.012, text))
        if mark:
            out.append((page, 0.92, y, 0.96, y + 0.012, mark[0]))
    return out


SCHEME = pieces(
    (1, 0.1, 0.1, "MARKING SCHEME ENGLISH LANGUAGE AND LITERATURE"), (1, 0.1, 0.2, "1. Read all instructions before marking."),
    (2, 0.4, 0.1, "SECTION A (Reading)"), (2, 0.1, 0.2, "1. Passage 3 Marks"), (2, 0.12, 0.25, "i. (B) a blue door", "1"),
    (2, 0.12, 0.3, "ii. honesty", "1"), (2, 0.12, 0.35, "iii. (Any one point)", "1"), (2, 0.2, 0.4, "2. he was tired"),
    (3, 0.4, 0.1, "SECTION B (Literature)"), (3, 0.1, 0.2, "2. Answer any one of the two extracts (A) or (B). 2 Marks"),
    (3, 0.12, 0.25, "(A)"), (3, 0.14, 0.3, "(i) the river", "1"), (3, 0.14, 0.35, "(ii) (C) calm", "1"), (3, 0.45, 0.4, "OR"),
    (3, 0.12, 0.45, "(B)"), (3, 0.14, 0.5, "(i) (A) a school", "1"), (3, 0.14, 0.55, "(ii) sadness", "1"),
    (4, 0.1, 0.2, "3. Answer any two of the following three questions. 2 x 3 = 6"), (4, 0.12, 0.3, "(i) she is brave and kind"),
    (4, 0.12, 0.4, "(ii) the storm destroyed the crop"), (4, 0.12, 0.5, "(iii) freedom matters to both"))
KNOWN = {(1, "", "i"), (1, "", "ii"), (1, "", "iii"), (2, "a", "i"), (2, "a", "ii"), (2, "b", "i"), (2, "b", "ii"),
         (3, "", "i"), (3, "", "ii"), (3, "", "iii")}


def test_the_whole_scheme_is_read_across_its_pages():
    found, report = scheme_english.draft(SCHEME, {}, 11)
    assert [(q["id"], q["marks"], q["page"]) for q in found] == [
        ("Q1(i)", 1, 2), ("Q1(ii)", 1, 2), ("Q1(iii)", 1, 2), ("Q2(a)(i)", 1, 3), ("Q2(a)(ii)", 1, 3), ("Q2(b)(i)", 1, 3),
        ("Q2(b)(ii)", 1, 3), ("Q3(i)", 3, 4), ("Q3(ii)", 3, 4), ("Q3(iii)", 3, 4)]
    assert (report["questions"], report["marks"], report["pages"], report["problems"]) == (3, "11", [1, 2, 3, 4], [])


def test_a_lost_page_is_named_and_blocks_marking():
    p = sheet_marking.Papers({"scheme": "ENGLISH scheme", "paper": "Maximum Marks : 11"}, {}, [], [x for x in SCHEME if x[0] != 4], 4)
    report = sheet_marking.scheme_report(p)
    assert report["blocked"] and (report["questions"], report["pages"], report["pages_total"]) == (2, 3, 4)
    assert "worth 11 marks" in " ".join(report["problems"]) and "page(s) 4" in " ".join(report["problems"])


def line(text, y, x=0.08, w=0.5):
    return {"id": text, "kind": "line", "box": [x, y, w, 0.02], "text": text, "confidence": 0.9}


def box(y, h, id="b"):
    return {"id": id, "kind": "answer", "box": [0.05, y, 0.85, h], "confidence": 0.9, "answer": None}


def test_a_heading_is_never_an_answer_and_the_written_number_wins():
    page = ([box(0.16, 0.3, "a1"), box(0.49, 0.1, "a2"), box(0.6, 0.1, "a3")],
            [line("SECTION B", 0.2, 0.4, 0.1), line("LITERATURE TEXT BOOK", 0.25, 0.35, 0.25), line("Ans 2 - (B)", 0.4, 0.4, 0.15),
             line("2.(B) (i)", 0.5, 0.08, 0.1), line("(A) a school", 0.501, 0.22), line("(ii)", 0.61, 0.08, 0.05), line("sadness", 0.612, 0.2)])
    (boxes,), _ = sheet_labels.number_boxes([page], KNOWN)
    assert [(b["id"], b["kind"], b.get("question"), b.get("question_from")) for b in boxes] == [
        ("a1", "heading", None, None), ("a2", "answer", "Q2(b)(i)", "read"), ("a3", "answer", "Q2(b)(ii)", "read")]


def test_an_answer_goes_on_over_the_page_and_two_answers_in_one_box_are_cut():
    pages = [([box(0.2, 0.5)], [line("Ans 1 (i) (B) a blue door", 0.21), line("(ii) honesty", 0.4), line("and more", 0.5, 0.2)]),
             ([box(0.2, 0.1)], [line("the end of it", 0.22, 0.2)])]
    (first, second), _ = sheet_labels.number_boxes(pages, KNOWN)
    assert [(b["question"], b["box"][1], round(b["box"][1] + b["box"][3], 3)) for b in first] == [("Q1(i)", 0.2, 0.396), ("Q1(ii)", 0.396, 0.7)]
    assert second[0]["question"] == "Q1(ii)"


@pytest.mark.parametrize("label, wrong", [("Ans 7", "not in the scheme"), ("Ans 2 (i)", "choice")])
def test_a_label_that_fits_no_question_is_left_open(label, wrong):
    (boxes,), _ = sheet_labels.number_boxes([([box(0.2, 0.2)], [line(label, 0.21, w=0.1), line("some words", 0.25, 0.2)])], KNOWN)
    assert boxes[0]["question_from"] != "read" and wrong in boxes[0]["note"]


def test_a_number_that_was_not_read_is_marked_for_checking():
    rows = [line("(i) (B) a blue door", 0.21), line("() honesty", 0.4)]
    (boxes,), _ = sheet_labels.number_boxes([([box(0.2, 0.1, "a"), box(0.39, 0.1, "b")], rows)], KNOWN)
    assert [(b["question"], b["question_from"]) for b in boxes] == [("Q1(i)", "order"), ("Q1(ii)", "order")]


def row(text, x=0.08):
    return {"page_no": 1, "box": [x, 0.2, 0.4, 0.02], "text": text, "confidence": 0.8}


@pytest.mark.parametrize("scheme, marks, text, got", [
    ("(B) a blue door", "1", "(i) (B) a blue door", "1"), ("(B) a blue door", "1", "(i) b. a blve door", "1"),
    ("(B) a blue door", "1", "(i) (C) a red gate", None), ("(B) a blue door", "1", "(i) (B) a red gate", None),
    ("(A) must / (D) might (1)", "1", "(viii) (D)", "1"), ("honesty / truth (1)", "1", "(ii) truth", "1"),
    ("learns", "1", "(ii) learn", None), ("(Any one point) he ran", "1", "(iii) he ran", None),
    ("the river", "2", "(i) the river", None), ("honesty", "1", "(ii)", None)])
def test_only_an_option_or_the_same_words_get_marks_and_never_zero(scheme, marks, text, got):
    found = sheet_english.check(scheme, marks, [row(text)])
    assert found["marks"] == got and found["reason"]


def test_questions_keep_their_scheme_page_and_marks():
    q = sheet_marking.build_questions("", "ENGLISH marking scheme", SCHEME)
    first = next(x for x in q if x["id"] == "Q2(b)(i)")
    assert (first["marks"], first["page"], first["options"][0][0]["description"]) == ("1", 3, "(A) a school")
    assert Fraction(first["marks"]) == 1
