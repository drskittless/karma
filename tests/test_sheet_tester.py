"""Answer Sheet Tester, stage 1: made-up pages and fake models only."""
import io
import threading
import time
from fractions import Fraction

import numpy as np
import pytest
from PIL import Image

from karma.access import Role
from karma.automark import LineReading
from karma.contracts import MarkResult, StepAward
from karma_ml.trained import Found, ModelUnavailable
from karma_web import auth, pdfs
from karma_web.api import create_app
from karma_web.config import Settings
from karma_web import scheme_layout, sheet_choice, sheet_marking, sheet_numbers
from karma_web.db import make_engine, make_sessionmaker
from tests.test_web_api import Client, PW, h

API = "/api/sheet-tester"


def app_for(tmp_path, on=True):
    st = Settings(app_dir=tmp_path, database_url="", render_dpi=72, session_hours=1, max_upload_mb=1, hwr_model="",
                  job_mode="off", allowed_origins=("http://localhost:5173",), sheet_tester=on, trained_dir="")
    app = create_app(st)
    with make_sessionmaker(make_engine(st.db_url))() as s:
        for name, role in (("admin", Role.ADMIN), ("teacher", Role.TEACHER), ("teacher2", Role.TEACHER),
                           ("scanner", Role.SCANNER)):
            auth.create_user(s, name, PW, role)
        s.commit()
    return Client(app)


class Fake:
    """Finds the dark block on the page, then one piece of evidence in each answer."""
    def __init__(self):
        self.missing, self.bad, self.loaded, self.seen = {}, {}, [], []
        self.gate, self.started = threading.Event(), threading.Event()
        self.gate.set()

    def problem(self, kind):
        return self.missing.get(kind, "")

    def load(self, kind):
        if kind in self.bad or kind in self.missing:
            raise ModelUnavailable(self.bad.get(kind) or self.missing[kind])
        self.loaded.append(kind)
        return self

    def find(self, rgb, regions=None):
        self.started.set()
        assert self.gate.wait(10)
        self.seen.append(rgb.shape)
        if regions is not None:
            return [Found((r[0], r[1], r[0] + 5, r[1] + 5), 0.4, i) for i, r in enumerate(regions)]
        ys, xs = (rgb[..., 0] < 100).nonzero()
        return [Found((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1), 0.8)] if len(xs) else []


class FakeReaders:
    """Page lines and one marker result, set by the test."""
    def __init__(self):
        self.page, self.result, self.asked, self.line, self.again = [], None, [], "", []

    def lines(self, rgb):
        return self.page

    def maths_line(self, rgb):
        self.again.append(rgb.shape)
        return self.line and {"text": self.line, "confidence": 0.9}

    def mark(self, req):
        self.asked.append(req)
        marks, route, reason = self.result
        steps = (StepAward("S1", marks or Fraction(0), "", 0.9),)
        return MarkResult(req.question_id, route, marks, req.max_marks, 0.9, steps, reason, "m", "v", 0.5, {}), []


@pytest.fixture
def client(tmp_path):
    c = app_for(tmp_path)
    c.fake = c.app.state.sheet_tester.models = Fake()
    c.readers = c.app.state.sheet_tester.readers = FakeReaders()
    yield c
    c.fake.gate.set()


def sheet(pages=1, fmt="PNG", size=(200, 400), **kw):
    ims = [Image.new("RGB", size, "white") for _ in range(pages)]
    for im in ims:
        im.paste("black", (20, 40, 60, 60))                 # x 0.1-0.3, y 0.1-0.15 of the page
    out = io.BytesIO()
    more = {"save_all": True, "append_images": ims[1:], "resolution": 150} if fmt == "PDF" else {}
    ims[0].save(out, fmt, **more, **kw)
    return out.getvalue()


def upload(c, who, data=None, name="a.png"):
    return c.post(f"{API}/sheet", files={"file": (name, data or sheet())}, headers=who)


def finish(c, who):
    for _ in range(500):
        s = c.get(API, headers=who).json()
        if not s["busy"]:
            return s
        time.sleep(0.01)
    raise AssertionError("the job did not finish")


def test_off_by_default_and_the_app_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv("KARMA_SHEET_TESTER", raising=False)
    assert Settings().sheet_tester is False
    (tmp_path / "sheet_tester").mkdir()
    c = app_for(tmp_path, on=False)
    assert c.get(API, headers=h(c, "teacher")).status_code == 404
    assert "sheet_tester" not in c.get("/api/health").json()["capabilities"]
    assert not (tmp_path / "sheet_tester").exists()          # leftovers go even when the setting is turned off


def test_setting_accepts_only_on_or_off(monkeypatch):
    monkeypatch.setenv("KARMA_SHEET_TESTER", "yes")
    with pytest.raises(ValueError, match="KARMA_SHEET_TESTER"):
        Settings()


def test_teachers_and_admins_only(client):
    assert client.get(API).status_code == 401
    scanner = h(client, "scanner")
    assert upload(client, scanner).status_code == 403
    calls = [("get", ""), ("get", "/pages/1/image"), ("post", "/run"), ("post", "/cancel"), ("delete", "")]
    assert {client.request(m, API + p, headers=scanner).status_code for m, p in calls} == {403}
    assert client.post(f"{API}/pages/1/turn", json={"degrees": 90}, headers=scanner).status_code == 403
    assert client.get(API, headers=h(client, "admin")).status_code == 200


def test_boxes_are_found_one_model_at_a_time_and_carry_no_marks(client):
    t = h(client, "teacher")
    assert len(upload(client, t, sheet(2, "PDF"), "a.pdf").json()["sheet"]["pages"]) == 2
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)["sheet"]
    assert (s["status"], s["done"], s["total"], client.fake.loaded) == ("done", 6, 6, ["region", "evidence"])
    a, e = s["pages"][1]["boxes"]
    assert a["box"] == pytest.approx([0.1, 0.1, 0.2, 0.05], abs=0.02) and a["confidence"] == 0.8
    assert (e["kind"], e["answer"], e["confidence"]) == ("evidence", a["id"], 0.4)
    assert a["suggestion"] is None and a["question"] is None        # finding boxes never suggests a mark


def test_a_sheet_belongs_to_the_person_who_uploaded_it(client):
    t, other = h(client, "teacher"), h(client, "teacher2")
    upload(client, t)
    assert client.get(API, headers=other).json()["sheet"] is None
    assert client.get(f"{API}/pages/1/image", headers=other).status_code == 404


def test_turning_a_page_drops_its_boxes_and_new_boxes_fit_the_turned_page(client):
    t = h(client, "teacher")
    upload(client, t)
    client.post(f"{API}/run", headers=t)
    finish(client, t)
    page = client.post(f"{API}/pages/1/turn", json={"degrees": 90}, headers=t).json()["sheet"]["pages"][0]
    assert (page["revision"], page["checked"], page["boxes"]) == (2, False, [])
    img = Image.open(io.BytesIO(client.get(f"{API}/pages/1/image", headers=t).content))
    assert img.size == (400, 200)
    client.post(f"{API}/run", headers=t)
    a = finish(client, t)["sheet"]["pages"][0]["boxes"][0]
    assert a["box"] == pytest.approx([0.85, 0.1, 0.05, 0.2])  # clockwise: the top edge is now on the right
    assert client.post(f"{API}/pages/1/turn", json={"degrees": 45}, headers=t).status_code == 422


def test_a_phone_photo_is_shown_upright_and_at_page_size(client):
    t, exif = h(client, "teacher"), Image.Exif()
    exif[0x0112] = 6                                          # "turn me 90 degrees clockwise"
    upload(client, t, sheet(fmt="JPEG", size=(4000, 3000), exif=exif), "a.jpg")
    img = Image.open(io.BytesIO(client.get(f"{API}/pages/1/image", headers=t).content))
    assert max(img.size) == 1754 and img.height > img.width


def test_missing_models_are_named_and_the_rest_keeps_working(client):
    t = h(client, "teacher")
    client.fake.missing["evidence"] = "file not found"
    upload(client, t)
    assert client.get(API, headers=t).json()["models"][1] == {"name": "Evidence finder", "problem": "file not found"}
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)["sheet"]
    assert s["status"] == "done" and "Evidence finder" in s["problems"][0]
    assert [b["kind"] for b in s["pages"][0]["boxes"]] == ["answer"] and s["pages"][0]["checked"]
    client.fake.missing["region"] = "file not found"
    r = client.post(f"{API}/run", headers=t)
    assert r.status_code == 422 and "Answer finder" in r.json()["detail"]
    assert client.get(f"{API}/pages/1/image", headers=t).status_code == 200


def test_a_bad_checksum_stops_the_job_with_the_reason(client):
    t = h(client, "teacher")
    client.fake.bad["region"] = "checksum does not match"
    upload(client, t)
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)["sheet"]
    assert (s["status"], s["pages"][0]["boxes"]) == ("failed", []) and "checksum does not match" in s["message"]


def test_without_a_models_folder_the_page_says_the_models_are_missing(tmp_path):
    c = app_for(tmp_path)
    assert all(m["problem"] for m in c.get(API, headers=h(c, "teacher")).json()["models"])


@pytest.mark.parametrize("data", [b"%PDF-1.7 broken", b"\x89PNG\r\n\x1a\nbroken", sheet()[:200], b"II*\x00tiff"])
def test_damaged_files_are_refused_and_the_old_sheet_stays(client, data):
    t = h(client, "teacher")
    old = upload(client, t).json()["sheet"]["id"]
    assert upload(client, t, data).status_code == 422
    assert client.get(API, headers=t).json()["sheet"]["id"] == old
    assert len(list(client.app.state.sheet_tester.folder.iterdir())) == 1


def test_limits_on_type_size_pages_and_pixels(client, monkeypatch):
    t = h(client, "teacher")
    assert upload(client, t, b"hello").status_code == 415
    assert upload(client, t, sheet() + b"0" * 1024 * 1024).status_code == 413
    monkeypatch.setattr(pdfs, "MAX_PAGES", 2)
    assert "limit is 2" in upload(client, t, sheet(3, "PDF")).json()["detail"]
    monkeypatch.setattr(pdfs, "MAX_IMAGE_PIXELS", 1000)
    assert upload(client, t).status_code == upload(client, t, sheet(1, "PDF")).status_code == 422


def test_cancel_stops_between_pages_and_only_one_job_runs(client):
    t, other = h(client, "teacher"), h(client, "teacher2")
    upload(client, t, sheet(3, "PDF"))
    upload(client, other)
    client.fake.gate.clear()
    client.post(f"{API}/run", headers=t)
    assert client.fake.started.wait(10)
    assert client.post(f"{API}/run", headers=other).status_code == 409
    assert upload(client, t).status_code == 409
    assert client.post(f"{API}/pages/1/turn", json={"degrees": 90}, headers=t).status_code == 409
    assert client.post(f"{API}/cancel", headers=t).json()["sheet"]["status"] == "stopping"
    client.fake.gate.set()
    s = finish(client, t)["sheet"]
    assert s["status"] == "cancelled" and len(client.fake.seen) == 1 and not any(p["checked"] for p in s["pages"])
    client.post(f"{API}/run", headers=t)
    assert finish(client, t)["sheet"]["status"] == "done"


def test_clear_all_deletes_files_and_results_even_during_a_job(client):
    t = h(client, "teacher")
    upload(client, t)
    client.fake.gate.clear()
    client.post(f"{API}/run", headers=t)
    assert client.fake.started.wait(10)
    assert client.delete(API, headers=t).json()["sheet"] is None
    assert list(client.app.state.sheet_tester.folder.iterdir()) == []
    client.fake.gate.set()
    assert finish(client, t)["sheet"] is None
    assert client.get(f"{API}/pages/1/image", headers=t).status_code == 404


def test_an_unexpected_error_does_not_repeat_its_text(client):
    t = h(client, "teacher")
    client.fake.find = lambda *a: 1 / 0
    upload(client, t)
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)["sheet"]
    assert s["status"] == "failed" and "ZeroDivisionError" in s["message"] and "division by" not in s["message"]


SCHEME = """SECTION A
Questions of 1 mark each
1. Answer (B) 23
2. Solution: x = 5
SECTION B
Questions of 2 marks each
3. Solution: 4 + 4 = 8
OR
3. Solution: 5 + 4 = 9
"""


def line(text, y=0.11):
    return {"text": text, "confidence": 0.9, "box": [0.1, y, 0.2, 0.02]}


def scheme_pdf():
    return pdfs.simple_text_pdf([SCHEME.splitlines() + ["The examiner should read every answer with care. " * 2] * 3])


def ready(c, who, text="1. (B)"):
    """Scheme and booklet uploaded, boxes found, answer 1-a1 read as `text`."""
    r = c.post(f"{API}/scheme/file", files={"file": ("s.pdf", scheme_pdf())}, headers=who)
    assert r.status_code == 200, r.text
    c.readers.page = [line(text)]
    upload(c, who)
    c.post(f"{API}/run", headers=who)
    return finish(c, who)


def answer(state):
    return next(b for b in state["sheet"]["pages"][0]["boxes"] if b["kind"] == "answer")


def ask(c, who, subject="maths", one="1-a1"):
    r = c.post(f"{API}/suggest", json={"subject": subject, "answer": one}, headers=who)
    assert r.status_code == 200, r.text
    return answer(finish(c, who))["suggestion"]


def test_scheme_becomes_questions_and_the_written_number_is_matched(client):
    t = h(client, "teacher")
    s = ready(client, t)
    assert s["scheme"] == "read" and [q["id"] for q in s["questions"]] == ["Q1", "Q2", "Q3"]
    assert [q["expected"] for q in s["questions"]] == ["B", "x = 5", ""]           # only the option letter is certain
    a = answer(s)
    assert (a["question"], a["question_from"], a["reading"]) == ("Q1", "read", "1. (B)")


def test_a_suggestion_is_advice_and_a_wrong_or_unclear_answer_is_never_0(client):
    t = h(client, "teacher")
    ready(client, t)
    assert ask(client, t)["marks"] == "1"
    for text, reason in (("1. (C)", "the scheme says (B)"), ("1. ~", "no option letter"), ("1. (B) (C)", "marks")):
        ready(client, t, text)
        client.put(f"{API}/answers/1-a1", json={"question": "Q1"}, headers=t)
        s = ask(client, t)
        assert s["marks"] is None and reason in s["reason"], text
    client.put(f"{API}/questions/Q2", json={"marks": "2", "expected": "5"}, headers=t)
    client.put(f"{API}/answers/1-a1", json={"question": "Q2"}, headers=t)
    client.readers.result = (Fraction(0), "teacher", "wrong")
    assert ask(client, t) == {"marks": None, "reason": "wrong", "read": [], "confidence": 0.9}


def test_the_user_can_correct_the_number_and_the_expected_answer(client):
    t = h(client, "teacher")
    ready(client, t)
    client.readers.result = (Fraction(1), "auto", "clear")
    ask(client, t)
    s = client.put(f"{API}/answers/1-a1", json={"question": "Q3"}, headers=t).json()
    assert (answer(s)["question_from"], answer(s)["suggestion"]) == ("you", None)       # the old suggestion goes
    assert "OR choice" in ask(client, t)["reason"] and not client.readers.asked
    assert client.put(f"{API}/questions/Q3", json={"marks": "2", "expected": "9; nine"}, headers=t).status_code == 200
    client.readers.result = (Fraction(2), "teacher", "check the working")
    assert ask(client, t)["marks"] == "2" and client.readers.asked[-1].steps[0].accepted == ("9", "nine")
    assert client.put(f"{API}/answers/1-a1", json={"question": "Q40"}, headers=t).status_code == 422
    assert client.put(f"{API}/questions/Q3", json={"marks": "lots", "expected": "9"}, headers=t).status_code == 422
    assert client.put(f"{API}/answers/9-a9", json={"question": "Q1"}, headers=t).status_code == 404


def test_written_english_goes_to_the_teacher(client):
    t = h(client, "teacher")
    ready(client, t, "2. a long answer")
    client.put(f"{API}/questions/Q2", json={"marks": "1", "expected": "a river"}, headers=t)
    client.readers.asked.clear()
    found = ask(client, t, "english")
    assert found["marks"] is None and "teacher" in found["reason"] and not client.readers.asked


TABLE = """Section A | 1 mark each
Question Stepwise marking points Marks
1 Ratios match, hence k = 2. Answer: (B). 1
2 The assertion is false. Answer:
(D).
1
Section B | 2 marks each
Question Stepwise marking points Marks
3(a) Substitution (1); value = 4 (1). 2
3(b) OR Use 3 + 4. (1) The sum is 7. (1) 2
Scheme | Page 2
4 Let the digit be x. (1)
Number = 94. (1) 2
5 A proof with no split. 2"""


def test_a_scheme_typed_as_a_table_is_read():
    q = sheet_marking.build_questions("", TABLE)
    assert [(x["id"], x["marks"], len(x["options"]), x["expected"]) for x in q] == [
        ("Q1", "1", 1, "B"), ("Q2", "1", 1, "D"), ("Q3", "2", 2, ""), ("Q4", "2", 1, "94"), ("Q5", "2", 1, "")]
    assert [s["marks"] for s in q[3]["options"][0]] == ["1", "1"]


def test_an_unreadable_scheme_does_not_hide_the_papers_questions():
    paper = ("In\0Section-A questions number 1 to 2 are MCQ of 1 mark each. In Section-B questions number 3 to 3 are\n"
             "carrying 2 marks each.\n1.\0 What is the value of x?\n2. Which of the angles is right?\n3. Prove that it is so.")
    assert [(x["id"], x["marks"], bool(x["text"])) for x in sheet_marking.build_questions(paper, "no layout")] == [
        ("Q1", "1", True), ("Q2", "1", True), ("Q3", "2", True)]


def numbered(rows, marks):
    """rows: (y, line text or None, has a box)."""
    boxes = [{"box": [0.1, y, 0.5, 0.05], "reading": t or "", "question": None, "question_from": None} for y, t, has in rows if has]
    sheet_numbers.number_boxes([(boxes, [{"text": t, "box": [0.1, y, 0.1, 0.02]} for y, t, _ in rows if t])], marks)
    return [(b["question"], b["question_from"]) for b in boxes]


def test_numbers_are_corrected_and_filled_from_the_order():
    ones = {n: "1" for n in range(1, 21)}
    assert numbered([(.1, "12.(C)", 1), (.2, None, 1), (.3, "(4) (B)", 1)], ones) == [("Q12", "read"), ("Q13", "order"), ("Q14", "order")]
    assert numbered([(.1, "12.(C)", 1), (.2, None, 1), (.3, "15) A", 1)], ones)[1] == (None, None)        # 13 or 14: not guessed
    long = {n: "5" for n in range(30, 39)}
    assert numbered([(.1, "35.", 1), (.3, "Therefore", 1), (.5, "86(1)", 1), (.7, "10-20", 1)], long) == [
        ("Q35", "read"), ("Q35", "order"), ("Q36", "order"), ("Q36", "order")]


def test_an_answer_in_several_boxes_is_marked_once(client):
    t = h(client, "teacher")
    ready(client, t)
    sheet_ = next(iter(client.app.state.sheet_tester._sheets.values()))
    first = answer({"sheet": {"pages": [{"boxes": sheet_.pages[0].boxes}]}})
    second = {**first, "id": "1-a9", "box": [0.1, 0.7, 0.2, 0.1]}
    sheet_.pages[0].boxes.append(second)
    client.put(f"{API}/questions/Q1", json={"marks": "1", "expected": "5"}, headers=t)
    client.readers.result = (Fraction(1), "auto", "clear")
    ask(client, t, one=None)
    assert len(client.readers.asked) == 1 and first["suggestion"]["marks"] == second["suggestion"]["marks"] == "1"


def test_a_scanned_scheme_is_read_when_the_job_runs(client):
    t = h(client, "teacher")
    r = client.post(f"{API}/scheme/file", files={"file": ("s.png", sheet())}, headers=t)
    assert (r.json()["scheme"], r.json()["questions"]) == ("scan", [])
    client.readers.page = [line(x) for x in SCHEME.splitlines()]
    upload(client, t)
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)
    assert s["scheme"] == "read" and len(s["questions"]) == 3


def test_papers_are_private_checked_and_cleared(client):
    t, other = h(client, "teacher"), h(client, "teacher2")
    ready(client, t)
    assert client.get(API, headers=other).json()["questions"] == []
    assert client.post(f"{API}/scheme/file", files={"file": ("s.pdf", b"%PDF-1.7 broken")}, headers=t).status_code == 422
    assert client.post(f"{API}/paper/file", files={"file": ("s.pdf", scheme_pdf())}, headers=h(client, "scanner")).status_code == 403
    s = client.delete(API, headers=t).json()
    assert (s["paper"], s["scheme"], s["questions"], s["sheet"]) == (None, None, [], None)


@pytest.mark.parametrize("text, qid, left", [
    (r"\[Q1.3x+7=22\]", "Q1", r"\[3x+7=22\]"), ("Ans 1) x = 5", "Q1", "x = 5"),
    (r"\[Q1.3x+7=22\]", "Q2", r"\[Q1.3x+7=22\]"), ("1.3x = 5", "Q1", "1.3x = 5"), ("Q12. x = 5", "Q1", "Q12. x = 5")])
def test_only_this_questions_own_label_is_removed(text, qid, left):
    lines = [LineReading(text, 0.9, 0.9, None, True), LineReading("Q1. x", 0.9, 0.9, None, True)]
    assert [ln.text for ln in sheet_marking.without_label(lines, qid)] == [left, "Q1. x"]


def test_the_papers_option_text_is_accepted_beside_the_letter():
    text = "Find k : (A) 1650 (B) 1600 (C) 165 cm (D) 1625 1 30/2/1 P.T.O."
    assert [sheet_marking.option_values(text, x) for x in "ACD"] == [("1650",), ("165 cm",), ("1625",)]
    assert sheet_marking.option_values("(A) 1 10 (B) 2", "A") == ("1/10",)
    assert sheet_marking.option_values("(A) 1 (B) 2 (A) 3", "A") == ()       # two lists run together: unclear


def printed(*lines, page=1):
    """Pieces of a scheme page: (y, x, text, marks column)."""
    out = []
    for y, x, text, mark in lines:
        out += [(page, x, y, x + 0.3, y + 0.01, text)] * bool(text) + [(page, 0.9, y, 0.92, y + 0.01, mark)] * bool(mark)
    return out


OFFICIAL = printed((.10, .4, "SECTION A", ""), (.12, .1, "This section has 2 questions carrying 1 mark each.", ""),
                   (.20, .07, "Answer : (C) 1 : 4", "1"), (.30, .2, "3", ""), (.31, .07, "Answer : (D)", "1"), (.32, .2, "4", ""),
                   (.40, .4, "SECTION B", ""), (.42, .1, "This section has 3 questions carrying 2 marks each.", ""),
                   (.50, .07, "Solution : (a) First way", "1"), (.53, .2, "x = 4", "1"), (.56, .4, "OR", ""),
                   (.60, .12, "(b) Second way", "½"), (.63, .2, "x = 5", "1½"), (.95, .5, "3", "P.T.O.")) + printed(
                   (.10, .07, "Solution : Let the length be l", "1 + ½"), (.14, .2, "l = 16 cm", "½"),
                   (.30, .07, "Solution : Solving the equations", "1"), (.34, .2, "x = 4 and y = 4", "2"), page=2)


def test_an_official_scheme_is_read_from_its_layout_without_question_numbers():
    q = scheme_layout.layout_draft(OFFICIAL, {})
    assert [(x["id"], str(x["marks"]), x["checked"], len(x["options"])) for x in q] == [
        ("Q1", "1", True, 1), ("Q2", "1", True, 1), ("Q3", "2", True, 2), ("Q4", "2", True, 1), ("Q5", "2", False, 1)]
    assert [x["options"][0]["steps"][-1]["check_result"] for x in q] == ["C", "D", "", "16 cm", ""]
    assert [str(s["marks"]) for s in q[3]["options"][0]["steps"]] == ["3/2", "1/2"]
    assert [str(s["marks"]) for s in q[4]["options"][0]["steps"]] == ["2"]      # 1 + 2 is not 2: one point, not checked


def test_printed_question_numbers_and_choices_are_followed():
    q = scheme_layout.layout_draft(printed(*[(.05 * n, .07, f"{n} .", "") for n in range(1, 5)],
        *[(.05 * n + .02, .07, "Sol. (B) 2", "1") for n in range(1, 5)], (.40, .07, "2 1 ( a ).", ""), (.45, .07, "6 ( a ).", ""),
        (.47, .07, "Sol. One way", "2"), (.50, .4, "OR", ""), (.52, .07, "6 ( b ).", ""), (.55, .07, "Sol. Another", "2")), {})
    assert [(x["id"], len(x["options"])) for x in q] == [("Q1", 1), ("Q2", 1), ("Q3", 1), ("Q4", 1), ("Q6", 2)]


def test_the_layout_reading_is_used_for_the_questions():
    q = sheet_marking.build_questions("", "Answer : (C) 1 : 4", OFFICIAL)
    assert [(x["id"], x["marks"], x["expected"]) for x in q][:2] == [("Q1", "1", "C"), ("Q2", "1", "D")] and len(q) == 5


def choice(texts, letter, *values):
    q = {"id": "Q3", "marks": "1", "text": "", "edited": False, "expected": letter,
         "options": [[{"description": f"({letter}) {values[0]}" if values else "", "marks": "1", "expected": letter}]]}
    return sheet_marking.suggest(q, sheet_marking.join_crops([np.zeros((9, 9, 3), np.uint8)]), "maths", None,
                                 [{"text": t, "confidence": 0.9, "page_no": 1, "box": [0.1, i / 20, 0.5, 0.03]} for i, t in enumerate(texts)])["marks"]


@pytest.mark.parametrize("texts, letter, value, marks", [
    (["Q3.", "Aus 3. (D) 62.5"], "D", "62·5", "1"), (["①13.", "Au13.(C)LP=40°"], "C", "P = 40", "1"),
    (["Q7.", "dust.(B) an i ational numer"], "B", "an irrational number", "1"),
    (["19.", "Aus 9.(A) Both Asstiou (A) and", "Reason true"], "A", "Both Assertion (A) and Reason are true", "1"),
    (["Aus9.(A)5"], "A", "5", "1"), (["3) (A) 12"], "A", "13", None), (["3. (C) 12"], "A", "12", None),
    (["not (B)"], "B", "4", None), (["(B) 4", "(C) 6"], "B", "4", None), (["(B) 4 or maybe something else"], "B", "4", None),
    (["Aus8. (8)49"], "B", "49", None)])
def test_a_clear_letter_with_its_own_text_counts_and_nothing_else_does(texts, letter, value, marks):
    assert choice(texts, letter, value) == marks


def text_line(text, y, x=0.1):
    return {"text": text, "confidence": 0.9, "box": [x, y, 0.3, 0.02]}


def answer_box(y, h):
    return {"kind": "answer", "box": [0.02, y, 0.9, h], "reading": "", "question": None, "question_from": None}


def test_the_top_of_a_page_belongs_to_the_question_before_until_the_next_written_number():
    marks = {n: "2" for n in range(21, 27)}
    pages = [([answer_box(0.1, 0.4), answer_box(0.52, 0.4)], [text_line("Q21.", 0.11), text_line("dus21.", 0.15), text_line("Q22.", 0.53), text_line("5x = 3", 0.6)]),
             ([answer_box(0.05, 0.55), answer_box(0.61, 0.35)], [text_line("-34y = 6-40", 0.08), text_line("3x = 3", 0.4), text_line("So x=1,y=1", 0.5), text_line("Q23.", 0.62), text_line("Aus 23.", 0.66)]),
             ([answer_box(0.05, 0.2), answer_box(0.3, 0.5)], [text_line("6 cm and 10 cm", 0.1), text_line("24.", 0.31), text_line("Au24.", 0.36)])]
    sheet_numbers.number_boxes(pages, marks)
    assert [[a["question"] for a in answers] for answers, _ in pages] == [["Q21", "Q22"], ["Q22", "Q23"], ["Q23", "Q24"]]


def final(texts, options, second=None, marks="2"):
    q = {"id": "Q22", "marks": marks, "text": "", "edited": False, "expected": "",
         "options": [[{"description": o, "marks": marks, "expected": ""}] for o in options]}
    q["finals"] = sheet_marking.final_answers(q["options"], Fraction(marks))
    rows = [{"page_no": 8, "box": [0.1, i / 20, 0.5, 0.03], "text": t, "confidence": 0.8} for i, t in enumerate(texts)]
    return sheet_marking.check_final(q, rows, lambda row: {"text": second[row["text"]], "confidence": 0.9} if second and row["text"] in second else None)


XY = "Solving the two equations to get x = 1 , y = 1"


@pytest.mark.parametrize("texts, options, second, marks", [
    (["3x = 3", "So, x=1, y=1"], [XY], None, "2"),
    (["y=1", "So, 2=1, y=1"], [XY], {"So, 2=1, y=1": r"\[so,x=1,y=1\]"}, "2"),
    (["So, x=1, y=2"], [XY], None, None), (["So, x=1, y=1"], [XY], {"So, x=1, y=1": r"\[x=7,y=1\]"}, None),
    (["x=60, y=30"], ["to get x = 30 ° y = 60 °"], None, None),                     # swapped
    (["PO = 8 + 8 = 16 cm"], ["AB = 8 × 2 = 16 cm"], None, "2"), (["PO = 15 cm"], ["AB = 8 × 2 = 16 cm"], None, None),
    (["x=30, y=60"], ["Solution is x = 6, y = 0 or (6, 0)", "to get x = 30 ° y = 60 °"], None, "2"),
    (["zeroes are -4 and -6"], ["Zeroes are – 6, – – 4"], None, "2"), (["nothing here"], [XY], None, None)])
def test_the_final_answer_is_compared_with_the_scheme_and_never_gives_0(texts, options, second, marks):
    got = final(texts, options, second)
    assert got["marks"] == marks and bool(got["final_ok"]) == (marks is not None)
    if marks:
        assert got["final_boxes"][-1]["page_no"] == 8 and "working was not checked" in got["reason"]


def test_proofs_and_questions_with_several_parts_have_no_final_answer():
    for text in ("Hence, √3 is an irrational number", "∠AOB + ∠COD = 180°", "Distance from A = 60 m Distance from B = 25 m", "(i) r = 5 cm (ii) h = 7 cm"):
        assert final(["r = 5 cm"], [text]) is None, text
    assert final(["r = 5 cm"], ["r = 5 cm"], marks="4") is None
