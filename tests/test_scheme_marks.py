"""D32: automatic scheme version names; question marks from the key's section headers; step marks printed in the
key when they add up, otherwise split equally. Synthetic text only."""
from __future__ import annotations

import re

import pytest
from fractions import Fraction

from karma_web import schemes_io as io
from tests.test_web_api import H, client, settings, setup_exam  # noqa: F401

KEY = """General Instructions
1. Evaluation is the most important process.
2. Follow the scheme.
SECTION A
This section has 2 multiple choice questions of 1 mark each.
1.
Sol. (b) 4 1
2.
Sol. (a) 7 1
SECTION B
This section has 2 very short answer type questions of 2 marks each.
3.
Sol. AD/DB = AE/EC
DE || BC
1
1
4.
(a)
Sol. x + y = 3
x = 2 and y = 1
½
½
½ + ½
OR
4.
(b)
Sol. some working
1
cos A
done
SECTION C
This section has 1 short answer type questions of 3 marks each.
5.
Sol. step one
step two
"""


def ticks(q):
    return [[s["ticks"] for s in o["steps"]] for o in q["options"]]


def test_draft_reads_section_marks_printed_step_marks_and_or_options():
    d = io.draft_from_text(KEY, "S", "v")
    qs = {q["id"]: q for q in d["questions"]}
    assert list(qs) == ["Q1", "Q2", "Q3", "Q4", "Q5"]          # instructions before SECTION A skipped
    assert qs["Q1"]["marks"] == "1" and qs["Q3"]["marks"] == "2" and qs["Q5"]["marks"] == "3"
    assert ticks(qs["Q3"]) == [[2, 2]] and qs["Q3"]["marks_from"] == "answer key"
    assert qs["Q4"]["choice_rule"] == "refer" and ticks(qs["Q4"])[0] == [1, 1, 2]
    assert ticks(qs["Q4"])[1] == [2, 2]                         # no readable marks: 2 marks split equally
    assert ticks(qs["Q5"]) == [[2, 2, 2]] and qs["Q5"]["marks_from"] == "split equally"
    assert io.incomplete(d) == []
    io.to_core(d, "admin")


def test_split_marks_fills_unset_steps_and_force_resplits():
    doc = {"tick": "1/2", "questions": [{"id": "Q1", "marks": "3", "options": [{"id": "A", "steps": [
        {"id": "S1", "ticks": 2}, {"id": "S2", "ticks": 0}, {"id": "S3", "ticks": 0}]}]}]}
    assert ticks(io.split_marks(doc)["questions"][0]) == [[2, 2, 2]]
    doc["questions"][0]["options"][0]["steps"][0]["ticks"] = 4
    assert ticks(io.split_marks(doc, force=True)["questions"][0]) == [[2, 2, 2]]
    doc["questions"][0]["options"][0]["steps"].append({"id": "S4", "ticks": 1})
    assert any("steps add up to 3.5, question is worth 3" in x for x in io.incomplete(doc))
    assert io.parse_marks("1½") == Fraction(3, 2) and io.parse_marks("½ + ½") == 1


def test_scheme_version_is_generated_when_left_empty(client, H):
    e, _ = setup_exam(client, H)
    r = client.post(f"/api/exams/{e['id']}/schemes", json={"version": ""}, headers=H["admin"])
    assert r.status_code == 200 and re.match(r"v\d+-[0-9a-f]{4}$", r.json()["version"])
    sid, doc = r.json()["id"], r.json()["doc"]
    doc["questions"] = [{"id": "Q1", "section": "", "title": "t", "marks": "2", "choice_rule": "single",
                         "options": [{"id": "A", "steps": [{"id": "S1", "ticks": 0, "description": "a"},
                                                           {"id": "S2", "ticks": 0, "description": "b"}]}]}]
    r = client.put(f"/api/schemes/{sid}", json={"doc": doc}, headers=H["admin"])
    assert ticks(r.json()["doc"]["questions"][0]) == [[2, 2]] and not r.json()["incomplete"]


PAPER = """General instructions
Section A, Questions no. 1 to 2 are MCQs.
Section B, Questions no. 3 to 4 are VSA type questions.
SECTION A
This section comprises MCQs of 1 mark each.
SECTION B
This section comprises VSA type questions of 2 marks
each.
"""

BLOCK_KEY = """Instructions 1. read carefully
MARKING SCHEME
Answer (A) 60                                                   1
----------------------------------------------
Answer (C) a segment                                            1
----------------------------------------------
Solution: working without readable marks
= 4
----------------------------------------------
                         OR
Solution (b): other method
----------------------------------------------
Solution: LCM x 18 = 306                                        1
LCM = 22,338                                                    1
----------------------------------------------
"""


def test_paper_marks_read_from_question_paper_instructions():
    pm = io.paper_marks(PAPER)
    assert pm == {"Q1": 1, "Q2": 1, "Q3": 2, "Q4": 2}


def test_unnumbered_key_read_by_answers_when_count_matches_paper():
    """D35: one 'Answer'/'Solution' per paper question, so every question keeps the key's text; Q4's printed marks
    are used and Q3 (no readable marks) gets the paper's 2 marks on its own steps."""
    d = io.draft_from_text(BLOCK_KEY, "S", "v", paper_text=PAPER)
    qs = d["questions"]
    assert [q["id"] for q in qs] == ["Q1", "Q2", "Q3", "Q4"]
    assert [q["marks_from"] for q in qs] == ["answer key", "answer key", "split equally", "answer key"]
    assert ticks(qs[2]) == [[4], [4]] and qs[2]["choice_rule"] == "refer"      # OR + "Solution (b)": option B
    assert ticks(qs[3]) == [[2, 2]] and "LCM" in qs[3]["options"][0]["steps"][0]["description"]
    assert io.incomplete(d) == []


GRAPHIC_KEY = """Answer (A) 60                                                   1
----------------------------------------------
                         OR
Solution: (a) sum of zeroes = -3<GRAPHIC>
          product of zeroes = -54<GRAPHIC>
          polynomial x2 + 3x - 54
                         OR
     (b)  other method                                        1
          done                                                1
----------------------------------------------
Solution: LCM x 18 = 306
          LCM = 22,338                                                    1
          check 22338 / 18<GRAPHIC>
""".replace("<GRAPHIC>", " " * 30)  # long trailing blank = unread mark graphic

GRAPHIC_PAPER = PAPER.replace("Questions no. 1 to 2", "Questions no. 1 to 1").replace("3 to 4", "2 to 3")


def test_unread_mark_graphics_become_steps_and_share_marks_equally():
    """Lines ending in a long blank (a ½ graphic in the PDF) are steps; a stray OR between answers is ignored."""
    qs = io.draft_from_text(GRAPHIC_KEY, "S", "v", paper_text=GRAPHIC_PAPER)["questions"]
    assert [q["id"] for q in qs] == ["Q1", "Q2", "Q3"]
    q2 = qs[1]
    assert q2["choice_rule"] == "refer" and ticks(q2) == [[2, 2], [2, 2]]   # 2 marks over the key's 2 steps
    assert q2["marks_from"] == "answer key / split equally"
    assert ticks(qs[2]) == [[2, 2]] and qs[2]["marks_from"] == "split equally"


def test_fit_steps_keeps_printed_marks_and_never_gives_a_step_zero():
    st = lambda t: {"id": "S", "ticks": t, "description": "x"}
    steps, how = io._fit_steps([st(2), st(0), st(0)], Fraction(2), Fraction(1, 2))
    assert [s["ticks"] for s in steps] == [2, 1, 1] and how == "split equally"
    steps, how = io._fit_steps([st(2), st(2), st(0)], Fraction(2), Fraction(1, 2))   # marks add up: fold the rest
    assert [s["ticks"] for s in steps] == [2, 2] and how == "answer key"
    steps, _ = io._fit_steps([st(0)] * 7, Fraction(2), Fraction(1, 2))                # more steps than ticks
    assert [s["ticks"] for s in steps] == [1, 1, 1, 1]


def _upload_key(client, H, eid):
    from karma_web import demo
    r = client.post(f"/api/exams/{eid}/scheme-pdf", files={"file": ("ms.pdf", demo.scheme_pdf())}, headers=H["admin"])
    assert r.status_code == 200, r.text
    return r.json()


def test_key_upload_activates_the_draft_when_every_check_passes(client, H, monkeypatch):
    """D38: a draft that passes every activation check is activated automatically, by the uploading admin."""
    monkeypatch.setattr("karma_web.pdfs.text_layer", lambda data: ENGLISH_KEY)
    e = client.post("/api/exams", json={"set_id": "EN-AUTO", "title": "en", "expected_pages": 4}, headers=H["admin"]).json()
    r = _upload_key(client, H, e["id"])
    assert r["draft_scheme"]["status"] == "signed" and r["auto_activation"].startswith("activated automatically")
    rows = client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["schemes"]
    assert [x["status"] for x in rows] == ["signed"] and rows[0]["max_marks"] in ("15", "15.0")


def test_key_upload_leaves_a_failing_draft_with_the_reason(client, H):
    e = client.post("/api/exams", json={"set_id": "AUTO-1", "title": "auto", "expected_pages": 4}, headers=H["admin"]).json()
    r = _upload_key(client, H, e["id"])                      # demo key: Q21/Q22 step marks unreadable
    assert r["draft_scheme"]["status"] == "draft"
    assert r["auto_activation"].startswith("left as a draft: ") and "marks not set" in r["auto_activation"]
    assert _upload_key(client, H, e["id"])["draft_scheme"]["version"].startswith("v2-")


def test_auto_activation_waits_once_marking_has_started(client, H, monkeypatch):
    from tests.test_web_api import ready_booklet
    e, _ = ready_booklet(client, H)                          # a sheet of this exam has started marking
    monkeypatch.setattr("karma_web.pdfs.text_layer", lambda data: ENGLISH_KEY)
    r = _upload_key(client, H, e["id"])
    assert r["draft_scheme"]["status"] == "draft" and "marking has started on 1 answer sheet" in r["auto_activation"]


def test_mcq_check_values_from_key_and_option_letter_matching():
    from karma_web.autoscore import _choice
    qs = io.add_checks([{"id": "Q1", "options": [{"id": "A", "steps": [
        {"id": "S1", "ticks": 2, "description": "Answer (C) a segment", "check_result": "", "check_method": ""}]}]},
        {"id": "Q2", "options": [{"id": "A", "steps": [
            {"id": "S1", "ticks": 2, "description": "LCM = 18", "check_result": "", "check_method": ""},
            {"id": "S2", "ticks": 2, "description": "so LCM x HCF = 306", "check_result": "", "check_method": ""}]}]}])
    assert (qs[0]["options"][0]["steps"][0]["check_result"], qs[0]["options"][0]["steps"][0]["check_method"]) == ("C", "choice")
    assert qs[1]["options"][0]["steps"][1]["check_result"] == "306" and not qs[1]["options"][0]["steps"][0]["check_result"]
    line = lambda t, c=0.95: {"text": t, "confidence": c}
    assert _choice([line("1. (c)")], "C")[0] == "award"
    assert _choice([line("Ans: c")], "C")[0] == "award"
    assert _choice([line("(b)")], "C")[0] == "no_award"                      # wrong letter: teacher decides
    assert _choice([line("(b)"), line("(c)")], "C")[0] == "no_award"         # two letters: teacher decides
    assert _choice([line("segment")], "C")[0] == "none"                      # nothing read: teacher


ENGLISH_KEY = """General Instructions
1. Evaluation is the most important process.
2. a. The marking scheme carries only suggested value points.
MARKING SCHEME
Section - A (4 Marks)
Reading
1. Objectives: to comprehend the passage
Marking: 3 marks - 1 mark for each correct answer
Answer any three questions from the four given below:          3x1=3
(i) Why is the river important?
Ans. it brings water
(any one)
(ii) Name two crops.
Ans. rice              (½ mark)
     wheat             (½ mark)
(iii) Where does it rise?
Ans. in the hills
(iv) What happens in summer?
Ans. it dries up
P a g e | 2
2. Complete the passage:          1
(i) Ans. (a) he was tired
Section - B (11 marks)
3. Attempt any one from (i) and (ii)          5
(i) Write a letter of enquiry.
Ans. LETTER
Format :1 Mark
Content :2 Marks
Expression: 2 Marks
(coherence, relevance of ideas - 1 mark
(ii) Write a paragraph on the graph.
Ans. ANALYTICAL PARAGRAPH
Content - 2 Marks
Analysis - 2 Marks
Expression - 1 Mark
4. Answer any two questions in 30-40 words each.          2x3=6
Marking: 3 marks for each correct answer
- Content: 2 marks
- Expression: 1 mark
(i) Describe the dragon.
Ans. Suggested Value Points: big teeth, spikes
(ii) How did the necklace change her life?
Ans. worked hard, saved every penny
(iii) Why is Amanda not lonely?
Ans. happy being alone
**********
"""


def test_english_key_parts_groups_or_options_and_rubrics():
    """D36: instructions skipped; 'any k of n' parts become grouped questions; 'any one from (i) and (ii)' are OR
    options; rubric lines and '(½ mark)' become steps; 'a x b = c' is read either way round."""
    d = io.draft_from_text(ENGLISH_KEY, "EN", "v")
    qs = {q["id"]: q for q in d["questions"]}
    assert list(qs) == ["Q1(i)", "Q1(ii)", "Q1(iii)", "Q1(iv)", "Q2", "Q3", "Q4(i)", "Q4(ii)", "Q4(iii)"]
    assert qs["Q1(i)"]["group"] == "Q1" and qs["Q1(i)"]["pick"] == 3 and qs["Q1(i)"]["section"] == "A"
    assert ticks(qs["Q1(i)"]) == [[2]] and ticks(qs["Q1(ii)"]) == [[1, 1]]
    assert qs["Q1(ii)"]["marks_from"] == "answer key" and qs["Q1(i)"]["marks_from"] == "split equally"
    assert ticks(qs["Q2"]) == [[2]]
    assert qs["Q3"]["choice_rule"] == "refer" and ticks(qs["Q3"]) == [[2, 4, 4], [4, 4, 2]]
    assert [s["description"].split(" —")[0] for s in qs["Q3"]["options"][0]["steps"]] == ["Format", "Content", "Expression"]
    assert ticks(qs["Q4(ii)"]) == [[4, 2]] and qs["Q4(ii)"]["pick"] == 2      # 2x3=6 with any two: 3 marks each
    assert io.incomplete(d) == []
    core = io.to_core(d, "admin")
    assert io.max_ticks(core, d) * core.tick == 3 + 1 + 5 + 6                # groups count only k parts


def test_extra_attempts_in_a_group_are_reported_not_counted():
    d = io.draft_from_text(ENGLISH_KEY, "EN", "v")
    assert io.groups_over_pick(d, {"Q1(i)", "Q1(ii)", "Q1(iii)", "Q4(i)"}) == []
    assert io.groups_over_pick(d, {"Q1(i)", "Q1(ii)", "Q1(iii)", "Q1(iv)"}) == ["Q1: 4 parts attempted, only 3 count"]


def test_admin_opening_an_exam_with_a_key_but_no_scheme_gets_one(client, H, monkeypatch):
    """A key uploaded before automatic drafting existed: opening the exam makes (and activates) the scheme."""
    from karma_web import db as kdb
    monkeypatch.setattr("karma_web.pdfs.text_layer", lambda data: ENGLISH_KEY)
    e = client.post("/api/exams", json={"set_id": "EN-OLD", "title": "en", "expected_pages": 4}, headers=H["admin"]).json()
    _upload_key(client, H, e["id"])
    from sqlalchemy.orm import Session
    with Session(client.app.state.engine) as s:              # simulate the old server: key stored, no scheme
        s.query(kdb.SchemeRow).filter_by(exam_id=e["id"]).delete()
        s.commit()
    assert client.get(f"/api/exams/{e['id']}", headers=H["teacher"]).json()["schemes"] == []   # only the admin
    rows = client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["schemes"]
    assert len(rows) == 1 and rows[0]["status"] == "signed"


def test_paper_maximum_corrects_a_mistyped_exam_maximum_then_activates(client, H, monkeypatch):
    """The admin typed 80; the paper prints 'Maximum Marks : 15' and the key's scheme totals 15: corrected, audited,
    activated. A paper that disagrees with the scheme changes nothing."""
    monkeypatch.setattr("karma_web.pdfs.text_layer", lambda data: ENGLISH_KEY)
    monkeypatch.setattr("karma_web.schemes_io.paper_max", lambda text: Fraction(15))   # paper prints 15
    e = client.post("/api/exams", json={"set_id": "EN-MAX", "title": "en", "expected_pages": 4, "max_marks": "80"},
                    headers=H["admin"]).json()
    from karma_web import demo
    client.post(f"/api/exams/{e['id']}/question-paper", files={"file": ("qp.pdf", demo.question_paper_pdf())}, headers=H["admin"])
    r = _upload_key(client, H, e["id"])
    assert r["draft_scheme"]["status"] == "signed"
    assert client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["max_marks"] == "15"


def test_paper_max_reads_the_printed_maximum():
    assert io.paper_max("Time: 3 hours   Maximum Marks : 40") == 40 and io.paper_max("no marks here") is None


def test_edited_draft_is_not_activated_automatically(client, H, monkeypatch):
    monkeypatch.setattr("karma_web.pdfs.text_layer", lambda data: ENGLISH_KEY)
    e = client.post("/api/exams", json={"set_id": "EN-ED", "title": "en", "expected_pages": 4, "max_marks": "99"},
                    headers=H["admin"]).json()
    r = _upload_key(client, H, e["id"])
    d = r["draft_scheme"]
    assert d["status"] == "draft" and "does not match the exam's maximum marks 99" in r["auto_activation"]
    full = client.get(f"/api/schemes/{d['id']}", headers=H["admin"]).json()
    client.put(f"/api/schemes/{d['id']}", json={"doc": full["doc"]}, headers=H["admin"])
    client.put(f"/api/exams/{e['id']}", json={"max_marks": "15"}, headers=H["admin"])
    rows = client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["schemes"]
    assert rows[-1]["status"] == "draft"                     # the admin edited it: the admin activates


def test_teacher_marks_an_extra_part_not_counted_and_the_total_follows():
    """D39: 4 parts of 'any three' attempted; the teacher rules one out (with a reason); it scores 0 as
    excluded_by_choice, the group is within its limit and nothing is unresolved."""
    from karma.audit import AuditLog
    from karma.domain import QuestionState
    from karma.marking.totals import compute
    from karma.marking.workspace import Decision, Workspace
    d = io.draft_from_text(ENGLISH_KEY, "EN", "v")
    core = io.to_core(d, "admin")
    core.activate("admin")
    ws = Workspace(core, "BK1", "EN", AuditLog())
    ev = (("BK1", 1, 1),)
    for k, qid in enumerate(["Q1(i)", "Q1(ii)", "Q1(iii)", "Q1(iv)"]):
        for st in core.question(qid).option("A").steps:
            ws.record(f"o{k}{st.id}", qid, "A", st.id, Decision.AWARD, ev, "teacher", ws.revision(qid))
    marked = {q for q, r in compute(core, ws).questions.items() if r.state is QuestionState.MARKED}
    assert io.groups_over_pick(d, marked) == ["Q1: 4 parts attempted, only 3 count"]
    with pytest.raises(ValueError):
        ws.set_not_counted("n0", "Q1(iv)", "", "teacher", ws.revision("Q1(iv)"))   # a reason is required
    ws.set_not_counted("n1", "Q1(iv)", "extra attempt; kept the first three", "teacher", ws.revision("Q1(iv)"))
    res = compute(core, ws)
    r4 = res.questions["Q1(iv)"]
    assert r4.state is QuestionState.EXCLUDED_BY_CHOICE and r4.ticks == 0 and "not counted" in r4.notes[0]
    marked = {q for q, r in res.questions.items() if r.state is QuestionState.MARKED}
    assert io.groups_over_pick(d, marked) == [] and "Q1(iv)" not in res.unresolved
    ws.set_not_counted("n2", "Q1(iv)", "", "teacher", ws.revision("Q1(iv)"), counted=True)          # undo
    assert compute(core, ws).questions["Q1(iv)"].state is QuestionState.MARKED
