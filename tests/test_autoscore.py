"""Machine draft scoring + teacher snippet review (synthetic data, stub reader). The stub's lines are test data."""
from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import null, select

from karma_web import demo, jobs, processing, reading
from karma_web.api import create_app
from karma_web.db import Document, DocumentJob, DocumentPage, MachineScore, Operation, Region, make_engine, make_sessionmaker
from karma_web.routers import machine
from karma_ml.hwr.recognizers import Reading
from tests.test_documents import wait_for
from tests.test_web_api import H, client, settings, setup_exam, upload_booklet  # noqa: F401


class _Stub:
    """Reads question numbers and two working lines on the first page it sees only (rotation-invariant key)."""
    name = "stub"

    def __init__(self):
        self.order: list[int] = []

    def read(self, img):
        key = int((img < 150).sum())
        if key not in self.order:
            self.order.append(key)
        if self.order.index(key) != 0:
            return []
        h = img.shape[0]
        y = lambda f: int(h * f)                                       # noqa: E731
        return [Reading("21. AP working", 0.95, (10, y(0.05), 300, y(0.08))),
                Reading("22) linear equations", 0.95, (10, y(0.50), 300, y(0.53))),
                Reading("x = 2", 0.95, (10, y(0.60), 300, y(0.63))),
                Reading("y = 7", 0.95, (10, y(0.70), 300, y(0.73)))]


def _exam_with_checkable_q22(client, H, second_check="9"):
    e, _ = setup_exam(client, H, signed=False)
    doc = demo.scheme_doc("v-auto")
    q22 = next(q for q in doc["questions"] if q["id"] == "Q22")
    q22["options"][0]["steps"][0]["check_result"] = "2"           # S1 checkable; S2 ("9") will not be found
    q22["options"][0]["steps"][1]["check_result"] = second_check
    sc = client.post(f"/api/exams/{e['id']}/schemes", json={"version": "v-auto", "doc": doc}, headers=H["admin"]).json()
    assert client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"]).status_code == 200
    return e


def test_scanner_bulk_gets_random_ids_and_teacher_reviews_only_doubtful_steps(client, H, monkeypatch):
    stub = _Stub()
    monkeypatch.setattr(processing, "_model", lambda st: (stub, ""))
    e = _exam_with_checkable_q22(client, H)
    # AI off: scored nothing, snippet review refused, manual marking unaffected
    r = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": ""},
                    files={"file": ("s1.pdf", demo.booklet_pdf("S1"))}, headers=H["scanner"])
    assert r.status_code == 200 and r.json()["booklet_id"].startswith("BK-")
    assert client.get(f"/api/booklets/{r.json()['id']}/machine-review", headers=H["teacher"]).status_code == 409

    client.post(f"/api/exams/{e['id']}/ai", json={"enabled": True, "authorisation_ref": "BOARD-AUTH-1", "confirm": True},
                headers=H["admin"])
    stub.order.clear()
    b = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": ""},
                    files={"file": ("s2.pdf", demo.booklet_pdf("S2", seed=3))}, headers=H["scanner"]).json()
    assert b["booklet_id"].startswith("BK-") and b["booklet_id"] != r.json()["booklet_id"]
    bid = b["id"]
    url = f"/api/booklets/{bid}/machine-review"
    assert client.get(url, headers=H["scanner"]).status_code == 403              # scanners never see scores
    mr = client.get(url, headers=H["teacher"]).json()
    by = {(i["question_id"], i["step_id"]): i for i in mr["items"]}
    assert by[("Q22", "S1")]["suggestion"] == "award" and not by[("Q22", "S1")]["needs_teacher"]
    assert by[("Q22", "S2")]["suggestion"] == "no_award" and by[("Q22", "S2")]["needs_teacher"]   # never silent zero
    assert all(i["needs_teacher"] for i in mr["items"] if i["question_id"] == "Q21")             # OR question
    assert by[("Q22", "S1")]["view_sha"] and by[("Q22", "S1")]["box"][1] > 0.4                   # snippet location
    assert mr["counts"] == {"needs_teacher": len(mr["items"]) - 1, "confident_open": 1, "decided": 0}

    # stricter cut-off: the same step goes to the teacher
    assert client.put(f"/api/exams/{e['id']}/review-threshold", json={"threshold": 0.99},
                      headers=H["teacher"]).status_code == 403
    client.put(f"/api/exams/{e['id']}/review-threshold", json={"threshold": 0.99}, headers=H["admin"])
    mr = client.post(f"/api/booklets/{bid}/auto-score", headers=H["teacher"]).json()
    assert mr["counts"]["confident_open"] == 0
    client.put(f"/api/exams/{e['id']}/review-threshold", json={"threshold": 0.9}, headers=H["admin"])
    client.post(f"/api/booklets/{bid}/auto-score", headers=H["teacher"])

    # not sent by the scanner yet → teacher cannot decide
    assert client.post(f"/api/booklets/{bid}/approve-confident", headers=H["teacher"]).status_code == 409
    client.post(f"/api/booklets/{bid}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{bid}/release", headers=H["scanner"]).status_code == 200

    assert client.post(f"/api/booklets/{bid}/approve-confident", headers=H["admin"]).status_code == 403
    mr = client.post(f"/api/booklets/{bid}/approve-confident", headers=H["teacher"]).json()
    assert mr["counts"]["confident_open"] == 0 and mr["counts"]["decided"] == 1
    # teacher decides the doubtful ones (overriding the machine on S2)
    for i in mr["items"]:
        if i["status"] == "open" and i["option_id"] == "A":
            dec = "award"
            r2 = client.post(f"/api/machine-scores/{i['id']}/decide", json={"decision": dec}, headers=H["teacher"])
            assert r2.status_code == 200, r2.text
    w = client.get(f"/api/booklets/{bid}/workspace", headers=H["teacher"]).json()
    assert {m["examiner"] for m in w["marks"]} == {"teacher"}                  # every mark is the teacher's
    res = client.get(f"/api/booklets/{bid}/result", headers=H["teacher"]).json()
    assert res["unresolved"] == [] and res["total"] == res["max_total"]
    r3 = client.post(f"/api/booklets/{bid}/signoff", json={"scheme_fingerprint": res["scheme_fingerprint"],
                                                          "questions": res["questions"]}, headers=H["teacher"])
    assert r3.status_code == 200                                               # teacher still finalises
    actions = [a["action"] for a in client.get("/api/audit?limit=3000", headers=H["admin"]).json()["entries"]]
    for a in ("machine_scored", "region_from_machine_location", "machine_score_decided", "review_threshold_set"):
        assert a in actions


def _maths_booklet(client, H, settings, monkeypatch):
    """A processed maths booklet with AI on; Q22 S1 checks the value "2" and S2 the option letter "B"."""
    stub = _Stub()
    monkeypatch.setattr(processing, "_model", lambda st: (stub, ""))
    e, _ = setup_exam(client, H, signed=False)
    doc = demo.scheme_doc("v-auto")
    first, second = next(q for q in doc["questions"] if q["id"] == "Q22")["options"][0]["steps"][:2]
    first["check_result"] = "2"
    second.update(check_result="B", check_method="choice", prerequisites=[])
    sc = client.post(f"/api/exams/{e['id']}/schemes", json={"version": "v-auto", "doc": doc}, headers=H["admin"]).json()
    assert client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"]).status_code == 200
    assert client.put(f"/api/exams/{e['id']}", json={"subject": "Mathematics"}, headers=H["admin"]).is_success
    client.post(f"/api/exams/{e['id']}/ai", json={"enabled": True, "authorisation_ref": "BOARD-AUTH-1", "confirm": True},
                headers=H["admin"])
    b = upload_booklet(client, H, e["id"])
    sessions = make_sessionmaker(make_engine(settings.db_url))
    with sessions() as s:
        pk = s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one().id
    return b, sessions, pk


def _rescore(sessions, booklet_pk):
    """{step id: (suggestion, needs_teacher, reason)} for Q22 after scoring again."""
    with sessions() as s:
        assert processing.auto_score(s, booklet_pk) is not None
        return {m.step_id: (m.suggestion, m.needs_teacher, m.reason)
                for m in s.query(MachineScore).filter_by(booklet_id=booklet_pk, question_id="Q22")}


@pytest.mark.parametrize("fails", [False, True])
def test_a_line_that_could_not_be_read_sends_the_answer_to_the_teacher(client, H, settings, monkeypatch, fails):
    class Maths:
        name = "stub-maths"

        def read_lines(self, img, boxes):
            low = [b[1] > img.shape[0] * 0.65 for b in boxes]
            if fails and any(low):
                raise RuntimeError("bad crop")
            return [Reading("x = 3" if second else "x = 2", 0.999, b, 0.95) for b, second in zip(boxes, low)]

    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)
    monkeypatch.setattr(processing, "_maths_model", lambda _: (Maths(), "stub-maths"))
    monkeypatch.setattr(processing, "content_boxes",
                        lambda p, _: [[0.3, y, 0.3, 0.02] for y in (0.6, 0.7)] if p.page_no == 1 else [])
    with sessions() as s:
        d = s.get(Document, pk)
        keys = [(p.page_no, p.revision) for p in s.query(DocumentPage).filter_by(document_id=pk)]
        processing._maths_pass(s, replace(settings, maths_model="stub-maths"), d, keys)
    got = _rescore(sessions, b["id"])
    assert got["S1"][:2] == ("none", True) and got["S2"][1]
    assert ("could not be read" in got["S1"][2]) is fails
    with sessions() as s:
        page = s.query(DocumentPage).filter_by(document_id=pk, page_no=1).one()
        assert page.maths_incomplete is fails and len(page.maths_lines) == (1 if fails else 2)


@pytest.mark.parametrize("maths_lines", [True, False])          # False: the PP-OCR line fallback
def test_an_incomplete_later_page_blocks_every_check_of_the_answer(client, H, settings, monkeypatch, maths_lines):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)

    def line(text, y, **extra):
        return {"text": text, "confidence": 0.999, "min_conf": 0.95, "box": [0.3, y, 0.3, 0.02], **extra}

    def score(incomplete):
        with sessions() as s:
            p1, p2 = s.query(DocumentPage).filter_by(document_id=pk).order_by(DocumentPage.page_no).all()[:2]
            p1.lines = [line("22) linear equations", 0.50), line("x = 2", 0.60), line("(B)", 0.70)]
            p1.maths_lines = [line("x = 2", 0.60, model="stub-maths")] if maths_lines else []
            p2.lines, p2.markers = [line("x = 2", 0.20)], []
            p2.maths_lines, p2.maths_incomplete = [], incomplete
            s.commit()
        return _rescore(sessions, b["id"])

    complete = score(False)
    assert complete["S1"][:2] == ("award", False) and complete["S2"][:2] == ("award", False)
    got = score(True)
    assert {(v[0], v[1]) for v in got.values()} == {("none", True)}
    assert all("could not be read" in v[2] for v in got.values())


def test_rotation_clears_the_incomplete_flag(client, H, settings, monkeypatch):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)
    with sessions() as s:
        s.query(DocumentPage).filter_by(document_id=pk, page_no=1).update({"maths_incomplete": True})
        s.commit()
    assert client.post(f"/api/booklets/{b['id']}/pages/1/rotate", json={"revision": 1, "degrees": 90},
                       headers=H["scanner"]).is_success
    with sessions() as s:
        assert s.query(DocumentPage).filter_by(document_id=pk, page_no=1).one().maths_incomplete is False


def test_maths_incomplete_migration_upgrades_and_downgrades(tmp_path):
    from alembic import command
    from sqlalchemy import inspect
    from karma_web.migrate import _config

    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"

    def columns():
        engine = make_engine(url)
        try:
            return {c["name"]: c for c in inspect(engine).get_columns("document_pages")}
        finally:
            engine.dispose()

    command.upgrade(_config(url), "407a1f63ac24")
    assert columns()["maths_incomplete"]["nullable"] is False
    command.downgrade(_config(url), "-1")
    assert "maths_incomplete" not in columns() and "maths_attempts" not in columns()
    command.upgrade(_config(url), "head")
    assert "maths_incomplete" in columns()


def _line(text, y, **extra):
    return {"text": text, "confidence": 0.999, "min_conf": 0.95, "box": [0.3, y, 0.3, 0.02], **extra}


def _maths_read(sessions, settings, monkeypatch, pk, read, *, second_page=False, load=None):
    """Lay out the Q22 answer (on page 2 as well with `second_page`), then run the maths stage: `read(y)` gives the
    Reading fields (text, confidence) for the line box at height y, or raises."""
    class Maths:
        name = "stub-maths"

        def read_lines(self, img, boxes):
            out = []
            for box in boxes:
                text, confidence = read(box[1] / img.shape[0])
                out.append(Reading(text, confidence, box, 0.95))
            return out

    with sessions() as s:
        p1, p2 = s.query(DocumentPage).filter_by(document_id=pk).order_by(DocumentPage.page_no).all()[:2]
        p1.lines = [_line("22) linear equations", 0.50), _line("x = 2", 0.60), _line("(B)", 0.70)]
        p2.lines, p2.markers = [_line("x = 3", 0.20)] if second_page else [], []
        s.query(DocumentPage).filter_by(document_id=pk).update({"maths_lines": null(), "maths_attempts": 0})
        s.commit()
    monkeypatch.setattr(processing, "_maths_model", load or (lambda _: (Maths(), "stub-maths")))
    monkeypatch.setattr(processing, "content_boxes", lambda p, _: [
        [0.3, y, 0.3, 0.02] for y in {1: (0.6, 0.7), 2: (0.2,) if second_page else ()}.get(p.page_no, ())])
    with sessions() as s:
        keys = [(p.page_no, p.revision) for p in s.query(DocumentPage).filter_by(document_id=pk)]
        processing._maths_pass(s, replace(settings, maths_model="stub-maths"), s.get(Document, pk), keys)
    with sessions() as s:
        return [(p.maths_lines if p.maths_lines is None else len(p.maths_lines), p.maths_attempts)
                for p in s.query(DocumentPage).filter_by(document_id=pk).order_by(DocumentPage.page_no)][:2]


@pytest.mark.parametrize("unread, error, attempts", [(2, RuntimeError, 1), (2, reading.ReadingBusy, 0),
                                                     (1, RuntimeError, 1), (1, reading.ReadingTimedOut, 1)])
def test_an_answer_with_one_page_unread_goes_to_the_teacher(client, H, settings, monkeypatch, unread, error, attempts):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)

    def read(y):
        if (y < 0.4) == (unread == 2):                              # the boxes of the page that is not read
            raise error("not read")
        return "x = 2", 0.999

    pages = _maths_read(sessions, settings, monkeypatch, pk, read, second_page=True)
    if error is not reading.ReadingTimedOut:                        # a timeout stops the pages after it
        assert pages[unread - 1] == (None, attempts) and pages[2 - unread][0] is not None
    got = _rescore(sessions, b["id"])
    assert {(v[0], v[1]) for v in got.values()} == {("none", True)}
    assert all("could not be read" in v[2] for v in got.values())


@pytest.mark.parametrize("error", [RuntimeError, reading.ReadingTimedOut])
def test_a_page_with_every_line_failed_goes_to_the_teacher(client, H, settings, monkeypatch, error):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)

    def read(y):
        raise error("not read")

    assert _maths_read(sessions, settings, monkeypatch, pk, read)[0] == (None, 1)
    got = _rescore(sessions, b["id"])
    assert set(got) >= {"S1", "S2"}                                  # S2 is the choice step
    assert {(v[0], v[1]) for v in got.values()} == {("none", True)}


@pytest.mark.parametrize("subject", ["Mathematics", "English"])
def test_ppocr_fallback_stays_when_no_maths_read_was_tried(client, H, settings, monkeypatch, subject):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)
    assert client.put(f"/api/exams/{b['exam_id']}", json={"subject": subject}, headers=H["admin"]).is_success

    def missing(_):
        raise reading.ReadingUnavailable("no weights")

    assert _maths_read(sessions, settings, monkeypatch, pk, None, load=missing)[0] == (None, 0)
    got = _rescore(sessions, b["id"])
    assert got["S1"][:2] == ("award", False) and got["S2"][:2] == ("award", False)


@pytest.mark.parametrize("error", [reading.ReadingBusy, reading.ReadingUnavailable])
def test_ppocr_lines_that_disagree_go_to_the_teacher(client, H, settings, monkeypatch, error):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)

    def no_model(_):
        raise error("no model")

    monkeypatch.setattr(processing, "_maths_model", no_model)
    with sessions() as s:
        page = s.query(DocumentPage).filter_by(document_id=pk, page_no=1).one()
        page.lines = [_line("22) linear equations", 0.50), _line("x = 2", 0.60), _line("x = 9", 0.70)]
        s.query(DocumentPage).filter_by(document_id=pk).update({"maths_lines": null(), "maths_attempts": 0})
        s.commit()
        keys = [(p.page_no, p.revision) for p in s.query(DocumentPage).filter_by(document_id=pk)]
        processing._maths_pass(s, replace(settings, maths_model="stub-maths"), s.get(Document, pk), keys)
        page = s.query(DocumentPage).filter_by(document_id=pk, page_no=1).one()
        assert (page.maths_lines, page.maths_attempts, page.maths_incomplete) == (None, 0, False)   # PP-OCR fallback
    got = _rescore(sessions, b["id"])
    assert got["S1"][:2] == ("none", True) and "disagrees" in got["S1"][2]


@pytest.mark.parametrize("lost", [("", 0.999), ("x = 2", 0.0)])
def test_a_blank_or_zero_confidence_line_counts_as_lost(client, H, settings, monkeypatch, lost):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)
    pages = _maths_read(sessions, settings, monkeypatch, pk, lambda y: ("x = 2", 0.999) if y < 0.65 else lost)
    assert pages[0] == (2, 0)                                        # both readings are kept
    got = _rescore(sessions, b["id"])
    assert got["S1"][:2] == ("none", True) and "could not be read" in got["S1"][2]


@pytest.mark.parametrize("calls", [
    [RuntimeError, RuntimeError, reading.ReadingBusy],              # the page, its first line, then busy
    [RuntimeError, reading.ReadingBusy],                            # busy straight after the page failed
    [RuntimeError, None, reading.ReadingBusy]])                     # one line read, then busy
def test_a_failed_line_is_remembered_when_the_model_then_becomes_busy(client, H, settings, monkeypatch, calls):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)
    todo = list(calls)

    def read(y):
        error = todo.pop(0)
        if error:
            raise error("not read")
        return "x = 2", 0.999

    assert _maths_read(sessions, settings, monkeypatch, pk, read)[0] == (None, 0)     # the attempt is given back
    assert not todo
    got = _rescore(sessions, b["id"])
    assert {(v[0], v[1]) for v in got.values()} == {("none", True)}
    # a later complete read clears it
    assert _maths_read(sessions, settings, monkeypatch, pk, lambda y: ("x = 2", 0.999))[0] == (2, 0)
    assert _rescore(sessions, b["id"])["S1"][:2] == ("award", False)


def test_teacher_decision_survives_the_worker_scoring_again(client, H, monkeypatch):
    """The document worker replaces open machine rows; it can do so between the mark and the row update."""
    stub = _Stub()
    monkeypatch.setattr(processing, "_model", lambda st: (stub, ""))
    e = _exam_with_checkable_q22(client, H)
    client.post(f"/api/exams/{e['id']}/ai", json={"enabled": True, "authorisation_ref": "BOARD-AUTH-1", "confirm": True},
                headers=H["admin"])
    stub.order.clear()
    bid = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "BK0001"},
                      files={"file": ("s.pdf", demo.booklet_pdf("BK0001"))}, headers=H["scanner"]).json()["id"]
    client.post(f"/api/booklets/{bid}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{bid}/release", headers=H["scanner"]).status_code == 200
    client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "BK0002"},      # its rows take the next ids,
                files={"file": ("s.pdf", demo.booklet_pdf("BK0002", seed=5))}, headers=H["scanner"])   # so ids move
    items = client.get(f"/api/booklets/{bid}/machine-review", headers=H["teacher"]).json()["items"]
    item = next(i for i in items if (i["question_id"], i["step_id"]) == ("Q22", "S1"))
    execute = machine.execute

    def execute_then_rescore(s, b, kind, *args, **kwargs):
        out = execute(s, b, kind, *args, **kwargs)
        if kind == "ws_step":
            with client.app.state.sessions() as worker:
                assert processing.auto_score(worker, bid) is not None
        return out

    monkeypatch.setattr(machine, "execute", execute_then_rescore)
    r = client.post(f"/api/machine-scores/{item['id']}/decide", json={"decision": "award"}, headers=H["teacher"])
    assert r.status_code == 200, r.text
    row = next(i for i in r.json()["items"] if (i["question_id"], i["step_id"]) == ("Q22", "S1"))
    assert (row["status"], row["decided_by"]) == ("accepted", "teacher")


def _scored_booklet(client, H, monkeypatch, second_check="9"):
    """A released booklet with machine rows for Q22 S1 and S2, marking not started."""
    stub = _Stub()
    monkeypatch.setattr(processing, "_model", lambda st: (stub, ""))
    e = _exam_with_checkable_q22(client, H, second_check)
    client.post(f"/api/exams/{e['id']}/ai", json={"enabled": True, "authorisation_ref": "BOARD-AUTH-1", "confirm": True},
                headers=H["admin"])
    stub.order.clear()
    bid = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "BK0001"},
                      files={"file": ("s.pdf", demo.booklet_pdf("BK0001"))}, headers=H["scanner"]).json()["id"]
    client.post(f"/api/booklets/{bid}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{bid}/release", headers=H["scanner"]).status_code == 200
    items = client.get(f"/api/booklets/{bid}/machine-review", headers=H["teacher"]).json()["items"]
    return bid, {i["step_id"]: i for i in items if i["question_id"] == "Q22"}


def _replace_row(client, mid, reused_by=None):
    """What the document worker can do at any moment: the row goes, and its id may be taken by another step."""
    with client.app.state.sessions() as s:
        old = s.get(MachineScore, mid)
        copy = {c.name: getattr(old, c.name) for c in MachineScore.__table__.columns}
        s.delete(old)
        s.commit()
        if reused_by:
            other = s.get(MachineScore, reused_by)
            s.add(MachineScore(**{**copy, "step_id": other.step_id, "suggestion": other.suggestion}))
            s.delete(other)
            s.commit()


def _marks(client, H, bid):
    w = client.get(f"/api/booklets/{bid}/workspace", headers=H["teacher"]).json()
    return [(m["step_id"], m["decision"]) for m in w.get("marks", [])]


@pytest.mark.parametrize("reused", [False, True])
def test_rescore_before_the_region_is_saved_keeps_the_step_the_teacher_saw(client, H, monkeypatch, reused):
    bid, items = _scored_booklet(client, H, monkeypatch)
    create = machine.create_region

    def rescore_then_create(*args, **kwargs):
        _replace_row(client, items["S1"]["id"], items["S2"]["id"] if reused else None)
        return create(*args, **kwargs)

    monkeypatch.setattr(machine, "create_region", rescore_then_create)
    r = client.post(f"/api/machine-scores/{items['S1']['id']}/decide", json={"decision": "award"}, headers=H["teacher"])
    assert r.status_code == 200, r.text
    assert _marks(client, H, bid) == [("S1", "award")]


@pytest.mark.parametrize("reused", [False, True])
def test_rescore_before_anything_is_written_asks_the_teacher_to_reload(client, H, monkeypatch, reused):
    bid, items = _scored_booklet(client, H, monkeypatch)
    check = machine.open_exam

    def rescore_after_read(*args):
        _replace_row(client, items["S1"]["id"], items["S2"]["id"] if reused else None)
        return check(*args)

    monkeypatch.setattr(machine, "open_exam", rescore_after_read)
    r = client.post(f"/api/machine-scores/{items['S1']['id']}/decide", json={"decision": "award"}, headers=H["teacher"])
    assert r.status_code == 409 and "reload" in r.text.lower(), r.text
    with client.app.state.sessions() as s:
        assert s.scalar(select(Region)) is None and s.scalar(select(Operation).where(Operation.kind == "start_marking")) is None


def test_approve_confident_skips_a_row_that_changed_meanwhile(client, H, monkeypatch):
    bid, items = _scored_booklet(client, H, monkeypatch, second_check="7")
    assert [items[k]["suggestion"] for k in ("S1", "S2")] == ["award", "award"]
    execute = machine.execute

    def change_the_second_row(s, b, kind, *args, **kwargs):
        out = execute(s, b, kind, *args, **kwargs)
        if kind == "ws_step":
            with client.app.state.sessions() as worker:
                row = worker.get(MachineScore, items["S2"]["id"])
                row.suggestion, row.ticks = "no_award", 0
                worker.commit()
        return out

    monkeypatch.setattr(machine, "execute", change_the_second_row)
    r = client.post(f"/api/booklets/{bid}/approve-confident", headers=H["teacher"])
    assert r.status_code == 200, r.text
    assert _marks(client, H, bid) == [("S1", "award")]
    assert r.json()["counts"]["decided"] == 1


def _turn(client, H, bid, page_no=1):
    return client.post(f"/api/booklets/{bid}/pages/{page_no}/rotate", json={"revision": 1, "degrees": 180},
                       headers=H["scanner"])


def _nothing_saved(client, H, bid):
    with client.app.state.sessions() as s:
        assert s.scalar(select(Region)) is None
        assert s.scalar(select(Operation).where(Operation.kind.in_(["start_marking", "ws_step"]))) is None
    assert _marks(client, H, bid) == []


@pytest.mark.parametrize("approve", [False, True])
def test_a_draft_from_before_a_turn_cannot_be_accepted(client, H, monkeypatch, approve):
    bid, items = _scored_booklet(client, H, monkeypatch)
    client.app.state.jobs.mode = "off"                       # no new drafts yet
    assert _turn(client, H, bid).status_code == 200
    if approve:
        client.post(f"/api/booklets/{bid}/approve-confident", headers=H["teacher"])
    else:
        client.post(f"/api/machine-scores/{items['S1']['id']}/decide", json={"decision": "award"}, headers=H["teacher"])
    _nothing_saved(client, H, bid)


def _rows(client, bid):
    with client.app.state.sessions() as s:
        return {(m.question_id, m.step_id): (m.id, m.status, m.page_no, m.box, m.created_at)
                for m in s.query(MachineScore).filter_by(booklet_id=bid)}


def _queued(client):
    with client.app.state.sessions() as s:
        return s.scalar(select(DocumentJob.document_id))


def _screen(items):
    """The approve-confident body for the confident drafts a screen shows."""
    return {"pages": [{"page_no": i["page_no"], "revision": i["revision"], "view_sha": i["view_sha"]}
                      for i in items if not i["needs_teacher"]]}


def test_decided_drafts_and_marks_survive_a_turn(client, H, monkeypatch):
    bid, items = _scored_booklet(client, H, monkeypatch)
    assert client.post(f"/api/machine-scores/{items['S1']['id']}/decide", json={"decision": "award"},
                       headers=H["teacher"]).status_code == 200
    client.app.state.jobs.mode = "off"
    before = _rows(client, bid)[("Q22", "S1")]
    assert _turn(client, H, bid, 2).status_code == 200                 # page 1 holds the drafts: all open ones go
    assert _rows(client, bid) == {("Q22", "S1"): before} and before[1] == "accepted"
    assert _marks(client, H, bid) == [("S1", "award")]
    audit = client.get("/api/audit?limit=3000", headers=H["admin"]).json()["entries"]
    assert next(a for a in audit if a["action"] == "page_rotated")["data"]["removed_drafts"] > 0
    assert client.app.state.jobs.run_one() is True
    assert _rows(client, bid)[("Q22", "S1")] == before and ("Q22", "S2") in _rows(client, bid)
    assert _marks(client, H, bid) == [("S1", "award")]


def test_a_turned_booklet_is_scored_again_and_the_new_drafts_can_be_accepted(client, H, monkeypatch):
    bid, items = _scored_booklet(client, H, monkeypatch)
    with client.app.state.sessions() as s:                             # as read from a page lying upside down
        doc = s.query(Document).filter_by(booklet_pk=bid).one()
        page = s.query(DocumentPage).filter_by(document_id=doc.id, page_no=1).one()
        page.lines = [{**ln, "box": [1 - ln["box"][0] - ln["box"][2], 1 - ln["box"][1] - ln["box"][3], *ln["box"][2:]]}
                      for ln in page.lines]
        page.markers = processing.find_markers(page.lines, 1)
        s.commit()
    assert _turn(client, H, bid).status_code == 200                    # inline: the queued job runs at once
    assert _queued(client) is None
    review = client.get(f"/api/booklets/{bid}/machine-review", headers=H["teacher"]).json()
    new = next(i for i in review["items"] if (i["question_id"], i["step_id"]) == ("Q22", "S1"))
    assert review["reading"] is False and new["view_sha"] != items["S1"]["view_sha"]
    assert new["box"] == pytest.approx(items["S1"]["box"], abs=0.001)   # where the answer lies on the turned page
    r = client.post(f"/api/machine-scores/{new['id']}/decide", headers=H["teacher"],
                    json={"decision": "award", "view_sha": new["view_sha"]})
    assert r.status_code == 200, r.text
    with client.app.state.sessions() as s:
        g = s.scalar(select(Region))
        assert [g.x, g.y, g.w, g.h] == new["box"]
    assert _marks(client, H, bid) == [("S1", "award")]


def test_no_scoring_while_the_booklet_is_waiting_to_be_read(client, H, monkeypatch):
    bid, _ = _scored_booklet(client, H, monkeypatch)
    url = f"/api/booklets/{bid}/machine-review"
    assert client.get(url, headers=H["teacher"]).json()["reading"] is False
    client.app.state.jobs.mode = "off"
    with client.app.state.sessions() as s:
        jobs.enqueue(s, s.query(Document).filter_by(booklet_pk=bid).one())
        s.commit()
    before = _rows(client, bid)
    r = client.post(f"/api/booklets/{bid}/auto-score", headers=H["teacher"])
    assert r.status_code == 409 and "being read" in r.text, r.text
    assert _rows(client, bid) == before
    assert client.get(url, headers=H["teacher"]).json()["reading"] is True
    assert client.app.state.jobs.run_one() is True
    assert client.get(url, headers=H["teacher"]).json()["reading"] is False
    assert client.post(f"/api/booklets/{bid}/auto-score", headers=H["teacher"]).status_code == 200


def test_a_screen_from_before_a_turn_saves_nothing_even_when_row_ids_are_reused(client, H, monkeypatch):
    bid, items = _scored_booklet(client, H, monkeypatch)
    assert _turn(client, H, bid).status_code == 200                    # inline: scored again at once
    now = _rows(client, bid)
    assert now[("Q22", "S1")][0] == items["S1"]["id"]                  # the same id, another reading
    r = client.post(f"/api/machine-scores/{items['S1']['id']}/decide", headers=H["teacher"],
                    json={"decision": "award", "view_sha": items["S1"]["view_sha"]})
    assert r.status_code == 409 and "turned" in r.text, r.text
    r = client.post(f"/api/booklets/{bid}/approve-confident", json=_screen(items.values()), headers=H["teacher"])
    assert r.status_code == 409 and "turned" in r.text, r.text
    _nothing_saved(client, H, bid)


def test_approve_confident_needs_every_page_it_accepts_from(client, H, monkeypatch):
    bid, items = _scored_booklet(client, H, monkeypatch)
    url = f"/api/booklets/{bid}/approve-confident"
    assert client.post(url, json={"pages": []}, headers=H["teacher"]).status_code == 409
    _nothing_saved(client, H, bid)
    assert client.post(url, json=_screen(items.values()), headers=H["teacher"]).status_code == 200
    assert _marks(client, H, bid) == [("S1", "award")]


def test_a_page_image_that_changed_after_the_row_was_read_saves_nothing(client, H, monkeypatch):
    bid, items = _scored_booklet(client, H, monkeypatch)
    check = machine.open_exam

    def change_after_read(*args):
        with client.app.state.sessions() as s:
            s.query(DocumentPage).filter_by(page_no=1).update({"view_sha": "0" * 64})
            s.commit()
        return check(*args)

    monkeypatch.setattr(machine, "open_exam", change_after_read)
    r = client.post(f"/api/machine-scores/{items['S1']['id']}/decide", json={"decision": "award"}, headers=H["teacher"])
    assert r.status_code == 409 and "reload" in r.text, r.text
    _nothing_saved(client, H, bid)


def test_a_page_turned_just_before_the_region_is_saved_gets_no_region_or_mark(client, H, monkeypatch):
    bid, items = _scored_booklet(client, H, monkeypatch)
    create = machine.create_region
    client.app.state.jobs.mode = "off"

    def turn_then_create(*args, **kwargs):
        assert _turn(client, H, bid).status_code == 200
        return create(*args, **kwargs)

    monkeypatch.setattr(machine, "create_region", turn_then_create)
    r = client.post(f"/api/machine-scores/{items['S1']['id']}/decide", json={"decision": "award"}, headers=H["teacher"])
    assert r.status_code == 409 and "turned" in r.text, r.text
    with client.app.state.sessions() as s:
        assert s.scalar(select(Region)) is None
    assert _marks(client, H, bid) == []


def test_a_refused_turn_keeps_the_drafts_and_queues_nothing(client, H, monkeypatch):
    bid, items = _scored_booklet(client, H, monkeypatch)
    assert client.post(f"/api/machine-scores/{items['S1']['id']}/decide", json={"decision": "award"},
                       headers=H["teacher"]).status_code == 200
    client.app.state.jobs.mode = "off"
    before = _rows(client, bid)
    assert _turn(client, H, bid).status_code == 409                    # a region is drawn on page 1
    assert _rows(client, bid) == before and _queued(client) is None


def partly_read_work(settings, *args):
    """Worker process entry: the maths reader fails on the lower of the two answer lines of page 1."""
    class Maths:
        name = "stub-maths"

        def read_lines(self, img, boxes):
            if any(b[1] > img.shape[0] * 0.65 for b in boxes):
                raise RuntimeError("bad crop")
            return [Reading("x = 2", 0.999, b, 0.95) for b in boxes]

    processing._model = lambda _: (_Stub(), "")
    processing._maths_model = lambda _: (Maths(), "stub-maths")
    processing.content_boxes = lambda p, _: [[0.3, y, 0.3, 0.02] for y in (0.6, 0.7)] if p.page_no == 1 else []
    jobs._work(settings, *args)


def test_a_page_the_document_worker_leaves_partly_read_goes_to_the_teacher(client, H, settings, monkeypatch):
    b, sessions, pk = _maths_booklet(client, H, settings, monkeypatch)
    with sessions() as s:
        page = s.query(DocumentPage).filter_by(document_id=pk, page_no=1).one()
        page.lines = [_line("22) linear equations", 0.50), _line("x = 2", 0.60), _line("(B)", 0.70)]
        s.query(DocumentPage).filter_by(document_id=pk).update({"maths_lines": null(), "maths_attempts": 0})
        s.query(MachineScore).delete()                              # every row seen below is the worker's
        jobs.enqueue(s, s.get(Document, pk))
        s.commit()

    def finished():
        with sessions() as s:
            return s.get(DocumentJob, pk) is None

    monkeypatch.setattr(jobs, "_work", partly_read_work)
    with TestClient(create_app(replace(settings, job_mode="process", maths_model="stub-maths"))):
        wait_for(finished)
    with sessions() as s:
        page = s.query(DocumentPage).filter_by(document_id=pk, page_no=1).one()
        assert page.maths_incomplete is True and len(page.maths_lines) == 1
        got = {m.step_id: m for m in s.query(MachineScore).filter_by(booklet_id=b["id"], question_id="Q22")}
        assert got["S1"].needs_teacher and got["S2"].needs_teacher
        assert got["S1"].suggestion == "none" and "could not be read" in got["S1"].reason
