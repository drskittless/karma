"""booklet_marker: scheme reading (no student fields), question numbers, region assignment, outcomes (never a machine
0), totals, teacher decisions and the upload form. Fakes only: no models, no real data."""
import json
from fractions import Fraction

import pytest

from karma.contracts.marking import MarkResult
from research.booklet_marker import scheme as S
from research.booklet_marker import site
from karma.contracts.marking import StepAward
from research.booklet_marker.pipeline import AUTO, LIKELY_RIGHT, LIKELY_WRONG, TEACHER, Region, assign, label_of, outcome

CRITERIA = {"questions": [{"question": "1", "maximum": 1}, {"question": "21", "maximum": 2}],
            "criteria": [{"question": "1", "criterion_id": "X-1-1", "expected": "B", "match": "Option", "maximum": 1,
                          "observed": "C", "proposed": 0, "examiner": 1},
                         {"question": "21", "criterion_id": "X-21-1", "expected": "Prime factors", "match": "Step",
                          "maximum": 1, "proposed": 1},
                         {"question": "21", "criterion_id": "X-21-2", "expected": "No factor 2", "match": "Step",
                          "maximum": 1}]}


def test_assessment_json_gives_mcq_and_maths_questions_and_ignores_student_fields():
    qs = S.load(json.dumps(CRITERIA))
    q1, q21 = qs
    assert (q1.kind, q1.steps[0].accepted, q1.max_marks) == ("mcq", ("B",), 1)
    assert (q21.kind, q21.max_marks, len(q21.steps)) == ("maths", 2, 2)
    assert not q21.checkable                                  # no accepted values: the teacher marks it
    text = repr(qs)
    assert "observed" not in text and "'C'" not in text       # the student's own answer never reaches the scheme


def test_plain_scheme_with_accepted_values():
    qs = S.load(json.dumps({"questions": [{"question": "1", "marks": 1, "answer": "(c)"},
                                          {"question": "22(i)", "marks": 1, "steps": [
                                              {"description": "probability", "marks": 1, "accepted": ["1/12"]}]}]}))
    assert qs[0].steps[0].accepted == ("C",)
    assert (qs[1].key, qs[1].steps[0].accepted, qs[1].checkable) == ("22i", ("1/12",), True)


@pytest.mark.parametrize("doc, why", [("nope", "not valid JSON"), ({"x": 1}, "questions"),
                                      ({"questions": []}, "no questions"),
                                      ({"questions": [{"question": "1", "marks": 1, "answer": "E"}]}, "not A, B, C or D"),
                                      ({"questions": [{"question": "1", "marks": 0, "answer": "A"}]}, "above 0"),
                                      ({"questions": [{"question": "1", "marks": 1, "answer": "A"},
                                                      {"question": "1", "marks": 1, "answer": "B"}]}, "twice")])
def test_bad_schemes_are_refused_with_a_reason(doc, why):
    with pytest.raises(S.SchemeError, match=why):
        S.load(doc if isinstance(doc, str) else json.dumps(doc))


QS = S.load(json.dumps({"questions": [{"question": "1", "marks": 1, "answer": "B"},
                                      {"question": "2", "marks": 1, "answer": "A"},
                                      {"question": "21", "marks": 2, "steps": [{"marks": 2, "accepted": ["5"]}]},
                                      {"question": "22(i)", "marks": 1, "steps": [{"marks": 1, "accepted": ["1/12"]}]},
                                      {"question": "22(ii)", "marks": 1, "steps": [{"marks": 1, "accepted": ["15/16"]}]}]}))


@pytest.mark.parametrize("text, want", [("1. (B)", "1"), ("1 (b)", "1"), ("Q.2 A", "2"), ("Ques 21. x = 5", "21"),
                                        ("22(i) P = 1/12", "22(i)"), ("22 (ii)", "22(ii)"), ("22ii", "22(ii)"),
                                        ("Q21", "21"), ("x = 5", None), ("7. (C)", None), ("", None),
                                        ("1650", None), ("2c. (C)", None), ("1r18 (C)", None), ("21 (b) x", None)])
def test_question_number_at_the_start_of_an_answer(text, want):
    assert label_of(text, QS) == want


def test_section_headings_and_a_single_part_are_understood():
    qs = S.load(json.dumps({"questions": [{"question": "21a", "marks": 2, "steps": [{"marks": 2, "accepted": ["5"]}]},
                                          {"question": "22(i)", "marks": 1, "steps": [{"marks": 1, "accepted": ["1"]}]},
                                          {"question": "22(ii)", "marks": 1, "steps": [{"marks": 1, "accepted": ["2"]}]}]}))
    assert label_of("SEC-B 21. P divides AB", qs) == "21a"
    assert label_of("Section C: 21 x", qs) == "21a"
    assert label_of("22. x", qs) is None                      # two parts: which one is not guessed


def test_an_option_letter_is_not_taken_for_a_subpart():
    assert label_of("2 (a)", QS) == "2"                       # "2a" is not in the scheme, so (a) is the answer


def test_unnumbered_regions_continue_maths_answers_but_never_multiple_choice():
    rs = [Region(1, (0, 0, 1, 1), 1, text=t) for t in ("1. (B)", "(A)", "21. 2x = 10", "x = 5", "2. A")]
    assign(rs, QS)
    assert [(r.question, r.how) for r in rs] == [("1", "number"), (None, ""), ("21", "number"), ("21", "continues"),
                                                 ("2", "number")]


def test_answers_are_never_placed_by_order_alone():
    rs = [Region(1, (0, 0, 1, 1), 1, text=t) for t in ("1. (B)", "(A)", "21. x = 5")]   # (A) sits where 2 would be
    assign(rs, QS)
    assert rs[1].question is None


def _result(route, reason, conf=0.9, marks=None, letter=None):
    steps = (StepAward("1-1", Fraction(0), f"option ({letter}) read: ..." if letter else "refer: ...", conf),)
    return MarkResult("1", route, marks, Fraction(1), conf, steps, reason, "m", "1", 0.6, {})


def test_outcomes_auto_suggested_and_teacher():
    mcq, maths = QS[0], QS[2]
    r = [Region(3, (0, 0, 1, 1), 1)]
    assert outcome(mcq, _result("auto", "ok", marks=Fraction(1), letter="B"), r).status == AUTO
    o = outcome(mcq, _result("teacher", "option (C) read, the scheme says (B): the teacher checks", letter="C"), r)
    assert (o.status, o.marks, o.suggested, o.pages) == (LIKELY_WRONG, None, 0, [3])
    o = outcome(mcq, _result("teacher", "other writing beside the option letter: the teacher marks", letter="B"), r)
    assert (o.status, o.marks, o.suggested) == (LIKELY_RIGHT, None, 1)      # a suggestion, never a mark
    o = outcome(mcq, _result("teacher", "other writing beside the option letter: the teacher marks", letter="D"), r)
    assert (o.status, o.suggested) == (LIKELY_WRONG, 0)
    low = outcome(mcq, _result("teacher", "option (C) read, the scheme says (B): the teacher checks", conf=0.3,
                               letter="C"), r)
    assert (low.status, low.suggested) == (TEACHER, None)    # a faint letter is not a suggestion
    many = outcome(mcq, _result("teacher", "several options read (B, C): the teacher marks"), r)
    assert many.status == TEACHER
    m = outcome(maths, _result("teacher", "a step is not evidenced: the teacher marks", marks=Fraction(1)), r)
    assert (m.status, m.marks, m.suggested) == (TEACHER, None, 1)   # maths is never "likely wrong"


def test_totals_count_teacher_marks_and_only_auto_model_marks():
    res = {"questions": [{"question": "1", "max_marks": "1", "status": "auto", "marks": "1", "teacher": None},
                         {"question": "2", "max_marks": "1", "status": "likely_wrong", "marks": None, "teacher": None},
                         {"question": "21", "max_marks": "2", "status": "teacher", "marks": None, "teacher": "3/2"}]}
    t = site.totals(res)
    assert (t["marks"], t["max_marks"], t["pending"], t["checked_by_teacher"]) == ("5/2", "4", 1, 1)


class FakeMarker:
    def mark(self, pdf, questions, progress):
        from research.booklet_marker.pipeline import Outcome
        progress("marking")
        return [Outcome(q.id, q.max_marks, LIKELY_WRONG if q.kind == "mcq" else TEACHER, None,
                        Fraction(0) if q.kind == "mcq" else None, "why", 0.9, [1], b"\x89PNG fake") for q in questions], []

    def free(self):
        pass


@pytest.fixture
def jobs(tmp_path):
    j = site.Jobs(tmp_path, 1, marker_factory=FakeMarker)
    yield j


def _wait(jobs, job):
    import time
    for _ in range(200):
        if all(b["state"] in ("done", "failed") for b in jobs.summary(job)["booklets"]):
            return
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_a_job_is_marked_and_teacher_decisions_are_checked(jobs):
    job = jobs.create(json.dumps(CRITERIA).encode(), None, [("MAT-04.pdf", b"%PDF-1.4 x")], "Maths")
    _wait(jobs, job)
    b = jobs.summary(job)["booklets"][0]
    assert b["state"] == "done" and b["totals"]["pending"] == 2 and b["totals"]["marks"] == "0"
    res = jobs.decide(job, b["id"], "1", 0)                   # one-click "Confirm 0"
    assert res["totals"]["marks"] == "0" and res["totals"]["pending"] == 1
    res = jobs.decide(job, b["id"], "21", "1.5")
    assert res["totals"]["marks"] == "3/2" and res["totals"]["pending"] == 0
    for bad in ("3", "-1", "0.3", "x"):
        with pytest.raises(ValueError):
            jobs.decide(job, b["id"], "21", bad)
    assert jobs.decide(job, b["id"], "21", None)["totals"]["pending"] == 1     # undo
    assert jobs.image(job, b["id"], "q_1.png") == b"\x89PNG fake"
    with pytest.raises(KeyError):
        jobs.image(job, b["id"], "../job.json")


def test_uploads_are_checked_before_anything_is_stored(jobs, tmp_path):
    with pytest.raises(S.SchemeError):
        jobs.create(b"{}", None, [("a.pdf", b"%PDF")], "x")
    with pytest.raises(S.SchemeError, match="not a PDF"):
        jobs.create(json.dumps(CRITERIA).encode(), None, [("a.pdf", b"hello")], "x")
    with pytest.raises(S.SchemeError, match="at least one"):
        jobs.create(json.dumps(CRITERIA).encode(), None, [], "x")
    assert list(tmp_path.iterdir()) == []


def test_unknown_ids_are_not_found(jobs):
    for call in (lambda: jobs.job("../x"), lambda: jobs.job("0" * 32), lambda: jobs.result("0" * 32, "1")):
        with pytest.raises(KeyError):
            call()


def test_upload_form_is_parsed():
    body = (b"--XX\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\nMaths\r\n"
            b"--XX\r\nContent-Disposition: form-data; name=\"booklets\"; filename=\"a.pdf\"\r\n"
            b"Content-Type: application/pdf\r\n\r\n%PDF-1\r\n"
            b"--XX\r\nContent-Disposition: form-data; name=\"booklets\"; filename=\"b.pdf\"\r\n"
            b"Content-Type: application/pdf\r\n\r\n%PDF-2\r\n--XX--\r\n")
    form = site.parse_form("multipart/form-data; boundary=XX", body)
    assert form["title"] == [("", b"Maths")]
    assert form["booklets"] == [("a.pdf", b"%PDF-1"), ("b.pdf", b"%PDF-2")]
