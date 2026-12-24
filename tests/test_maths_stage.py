"""T033-T035: maths reader stage in document processing, maths_lines scoring and the region-read endpoint, with
stub readers only (no model is loaded)."""
from __future__ import annotations

import contextlib
import dataclasses

import pytest

from karma.audit import AuditLog  # noqa: F401  (keeps import order stable with the other web tests)
from karma_ml.hwr import recognizers
from karma_ml.hwr.recognizers import Reading
from karma_web import autoscore, demo, processing, reading
from karma_web.db import Document, DocumentPage, MachineScore, make_engine, make_sessionmaker
from tests.test_web_api import H, client, setup_exam, upload_booklet, region, ws  # noqa: F401
from tests.test_web_api import settings as base_settings


@pytest.fixture
def settings(base_settings):
    return dataclasses.replace(base_settings, maths_model="stub-maths")


class _Text:
    """PP-OCR stand-in: question numbers and two working lines on the first page it sees."""
    name = "stub"

    def __init__(self):
        self.seen: list[int] = []

    def read(self, img):
        key = int((img < 150).sum())
        if key not in self.seen:
            self.seen.append(key)
        if self.seen.index(key) != 0:
            return []
        h = img.shape[0]
        y = lambda f: int(h * f)                                       # noqa: E731
        return [Reading("21. AP working", 0.95, (10, y(0.05), 300, y(0.08))),
                Reading("22) linear equations", 0.95, (10, y(0.50), 300, y(0.53))),
                Reading("x = 2", 0.95, (10, y(0.60), 300, y(0.63))),
                Reading("y = 7", 0.95, (10, y(0.70), 300, y(0.73)))]


class StubMaths:
    name = "stub-maths"
    files = ()
    calls = 0
    fail = False
    latex = "x = 2"
    conf, low = 0.97, 0.9

    def __init__(self, threads=1):
        pass

    def read_lines(self, bgr, boxes):
        type(self).calls += 1
        if type(self).fail:
            raise RuntimeError("model blew up")
        return [Reading(type(self).latex, type(self).conf, tuple(b), type(self).low) for b in boxes]

    def read(self, bgr):
        return [Reading(r"x = 3 \pm 1", 0.8, (0, 0, 5, 5), 0.7)]


@pytest.fixture(autouse=True)
def stub_reader(monkeypatch):
    StubMaths.calls, StubMaths.fail, StubMaths.latex, StubMaths.conf, StubMaths.low = 0, False, "x = 2", 0.97, 0.9
    monkeypatch.setitem(recognizers.RECOGNISERS, "stub-maths", StubMaths)
    monkeypatch.setattr(reading, "_models", {})
    monkeypatch.setattr(reading, "_errors", {})
    monkeypatch.setattr(processing, "_model", lambda st: (_Text(), ""))


def _exam(client, H, subject="Mathematics", ai=False, check=True):
    e, _ = setup_exam(client, H, signed=False)
    doc = demo.scheme_doc("v-auto")
    q22 = next(q for q in doc["questions"] if q["id"] == "Q22")
    if check:
        q22["options"][0]["steps"][0]["check_result"] = "2"
    sc = client.post(f"/api/exams/{e['id']}/schemes", json={"version": "v-auto", "doc": doc}, headers=H["admin"]).json()
    assert client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"]).status_code == 200
    client.put(f"/api/exams/{e['id']}", json={"subject": subject}, headers=H["admin"])
    if ai:
        client.post(f"/api/exams/{e['id']}/ai", json={"enabled": True, "authorisation_ref": "BOARD-AUTH-1",
                                                      "confirm": True}, headers=H["admin"])
    return e


def _pages(settings, doc_id):
    S = make_sessionmaker(make_engine(settings.db_url))
    with S() as s:
        d = s.query(Document).filter_by(doc_id=doc_id).one()
        rows = s.query(DocumentPage).filter_by(document_id=d.id).order_by(DocumentPage.page_no).all()
        return S, d.id, [(r.page_no, r.revision, r.maths_lines, r.lines, r.markers) for r in rows]


def _upload(client, H, e, bid="BK0001"):
    return upload_booklet(client, H, e["id"], bid)


def test_maths_exam_fills_maths_lines_and_keeps_ppocr_lines(client, H, settings):
    e = _exam(client, H)
    b = _upload(client, H, e)
    _, _, pages = _pages(settings, b["document"]["doc_id"])
    p1 = pages[0]
    assert StubMaths.calls >= 1
    assert p1[2] and all(ln["model"] == "stub-maths" and ln["latex"] == "x = 2" and ln["text"] == "x=2"
                         and ln["min_conf"] == 0.9 and len(ln["box"]) == 4 for ln in p1[2])
    assert [ln["text"] for ln in p1[3]] == ["21. AP working", "22) linear equations", "x = 2", "y = 7"]
    assert [m["number"] for m in p1[4]] == [21, 22]
    assert all(p[2] == [] for p in pages[1:])                  # no content lines: read, empty, not NULL
    assert "stub-maths maths reading on 1 page(s)" in b["document"]["message"]
    actions = [a["action"] for a in client.get("/api/audit?limit=3000", headers=H["admin"]).json()["entries"]]
    assert "maths_reading_done" in actions


def test_text_exam_never_calls_maths_reader(client, H, settings):
    e = _exam(client, H, subject="English")
    b = _upload(client, H, e)
    _, _, pages = _pages(settings, b["document"]["doc_id"])
    assert StubMaths.calls == 0 and all(p[2] is None for p in pages)


def test_maths_reader_failure_leaves_sheet_markable(client, H, settings):
    StubMaths.fail = True
    e = _exam(client, H)
    b = _upload(client, H, e)
    assert b["document"]["status"] == "processed"
    assert "maths reading stopped" in b["document"]["message"] and "model blew up" in b["document"]["message"]
    _, _, pages = _pages(settings, b["document"]["doc_id"])
    assert pages[0][2] is None and [ln["text"] for ln in pages[0][3]][0] == "21. AP working"
    client.post(f"/api/booklets/{b['id']}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{b['id']}/release", headers=H["scanner"]).status_code == 200
    assert client.post(f"/api/booklets/{b['id']}/start-marking", headers=H["teacher"]).status_code == 200
    assert region(client, H, b["id"], "Q21", "A").status_code == 200
    assert ws(client, H, b["id"])["regions"]
    log = client.get("/api/audit?limit=3000", headers=H["admin"]).json()["entries"]
    assert any(a["action"] == "maths_reading_failed" for a in log)


def test_resume_reads_only_pages_not_yet_read(client, H, settings):
    e = _exam(client, H)
    b = _upload(client, H, e)
    S, doc_pk, pages = _pages(settings, b["document"]["doc_id"])
    n = StubMaths.calls
    with S() as s:
        d = s.get(Document, doc_pk)
        row = s.query(DocumentPage).filter_by(document_id=doc_pk, page_no=1).one()
        row.maths_lines = None
        s.commit()
        assert processing._maths_pass(s, settings, d, [(p[0], p[1]) for p in pages]) != ""
    assert StubMaths.calls == n + 1
    with S() as s:
        d = s.get(Document, doc_pk)
        processing._maths_pass(s, settings, d, [(p[0], p[1]) for p in pages])   # nothing left to read
    assert StubMaths.calls == n + 1


def _line(text, conf=0.97, low=0.9):
    return {"latex": text, "text": text, "confidence": conf, "min_conf": low, "box": [0, 0, 1, 1], "model": "m"}


def test_maths_scoring_cases():
    sug, conf, line, low, _ = autoscore._maths([_line("x = 4")], "4", "")
    assert (sug, line, conf, low) == ("award", "x = 4", 0.97, 0.9)
    sug, *_ = autoscore._maths([{**_line("x = 4"), "text": ""}], "4", "")          # \pm: no linear form -> teacher
    assert sug == "none"
    sug, *_ = autoscore._maths([_line("3 + 4 = 8")], "4", "")                      # invalid transition
    assert sug == "no_award"
    sug, _, _, _, why = autoscore._maths([_line("x = 4"), _line("x = 5", 0.9)], "4", "")   # contradiction
    assert sug == "none" and "disagrees" in why
    sug, *_ = autoscore._maths([_line("x = 4"), _line("y = 7", 0.9)], "4", "")      # unrelated line: still award
    assert sug == "award"
    assert autoscore.maths_version("texteller-3.0@abcdef012345678901234567890123456789012345678901234567890123456789"
                                   ).__len__() <= 64


def _scores(settings, bid):
    S = make_sessionmaker(make_engine(settings.db_url))
    with S() as s:
        return {(m.question_id, m.step_id): (m.suggestion, m.needs_teacher, m.model_version)
                for m in s.query(MachineScore).filter(MachineScore.booklet_id == bid).all()}


@pytest.mark.parametrize("conf,low,latex,needs", [
    (0.995, 0.95, "x = 2", False), (0.80, 0.95, "x = 2", True), (0.995, 0.3, "x = 2", True), (0.995, 0.95, "x = 9", True),
    (0.97, 0.95, "x = 2", True), (0.995, 0.85, "x = 2", True)])
def test_autoscore_uses_maths_lines_and_gates(client, H, settings, conf, low, latex, needs):
    StubMaths.conf, StubMaths.low, StubMaths.latex = conf, low, latex
    e = _exam(client, H, ai=True)
    b = _upload(client, H, e)
    got = _scores(settings, b["id"])[("Q22", "S1")]
    assert got[1] is needs and got[2].startswith("autoscore-2 (stub-maths") and len(got[2]) <= 64
    assert got[0] == ("award" if latex == "x = 2" else "no_award")


def test_text_exam_scores_from_ppocr_lines(client, H, settings):
    e = _exam(client, H, subject="English", ai=True)
    b = _upload(client, H, e)
    got = _scores(settings, b["id"])[("Q22", "S1")]
    assert got == ("award", False, autoscore.MODEL_VERSION)


def test_exam_dto_returns_review_threshold(client, H):
    e = _exam(client, H)
    assert client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["review_threshold"] == 0.9
    client.put(f"/api/exams/{e['id']}/review-threshold", json={"threshold": 0.95}, headers=H["admin"])
    assert client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["review_threshold"] == 0.95


def _ready(client, H, subject="Mathematics"):
    e = _exam(client, H, subject=subject)
    b = _upload(client, H, e)
    client.post(f"/api/booklets/{b['id']}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{b['id']}/release", headers=H["scanner"]).status_code == 200
    assert client.post(f"/api/booklets/{b['id']}/start-marking", headers=H["teacher"]).status_code == 200
    assert region(client, H, b["id"], "Q21", "A").status_code == 200
    return b, ws(client, H, b["id"])["regions"][0]["id"]


def test_region_read_maths_returns_linear_text_and_latex(client, H):
    b, rid = _ready(client, H)
    r = client.post(f"/api/regions/{rid}/machine-reading", headers=H["teacher"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["model"] == "stub-maths" and out["latex"] == r"x = 3 \pm 1" and out["text"] == r"x = 3 \pm 1"
    reg = ws(client, H, b["id"])["regions"][0]
    assert reg["machine_reading"]["model"] == "stub-maths" and reg["transcription"] is None   # unconfirmed


def test_region_read_503_when_busy_or_unavailable_and_manual_still_works(client, H, monkeypatch):
    b, rid = _ready(client, H)

    @contextlib.contextmanager
    def busy(name, timeout=0):
        raise reading.ReadingBusy("busy")
        yield
    monkeypatch.setattr(reading, "inference", busy)
    assert client.post(f"/api/regions/{rid}/machine-reading", headers=H["teacher"]).status_code == 503
    monkeypatch.undo()
    monkeypatch.setitem(recognizers.RECOGNISERS, "stub-maths", None)               # constructor fails
    monkeypatch.setattr(reading, "_models", {})
    assert client.post(f"/api/regions/{rid}/machine-reading", headers=H["teacher"]).status_code == 503
    assert client.post(f"/api/regions/{rid}/transcription", json={"text": "x = 2"}, headers=H["teacher"]).status_code == 200
    assert ws(client, H, b["id"])["regions"][0]["transcription"] == "x = 2"


def test_health_reports_reader_states(client):
    h = client.get("/api/health").json()
    assert h["readers"]["text"]["state"] == "off"
    assert h["readers"]["maths"]["model"] == "stub-maths"


def test_health_hides_reasons_from_public_admin_endpoint_shows_them(client, H):
    pub = client.get("/api/health").json()["readers"]
    assert all(set(v) <= {"model", "state"} for v in pub.values())
    assert client.get("/api/admin/readers").status_code == 401
    assert client.get("/api/admin/readers", headers=H["teacher"]).status_code == 403
    assert client.get("/api/admin/readers", headers=H["admin"]).json()["maths"]["model"] == "stub-maths"


def test_reprocess_reads_pages_skipped_after_failure_without_rerunning_ppocr(client, H, settings):
    StubMaths.fail = True
    e = _exam(client, H)
    b = _upload(client, H, e)
    S, doc_pk, pages = _pages(settings, b["document"]["doc_id"])
    assert pages[0][2] is None
    with S() as s:
        assert processing._missing_pages(s, s.get(Document, doc_pk))
    StubMaths.fail = False
    ppocr = []
    processing._model = lambda st: (ppocr.append(1) or _Text(), "")
    assert client.post(f"/api/documents/{b['document']['doc_id']}/process", headers=H["scanner"]).status_code == 200
    _, _, pages = _pages(settings, b["document"]["doc_id"])
    assert pages[0][2] and all(p[2] is not None for p in pages)
    with S() as s:
        assert not processing._missing_pages(s, s.get(Document, doc_pk))


def test_rotate_clears_maths_lines_for_rereading(client, H, settings):
    e = _exam(client, H)
    b = _upload(client, H, e)
    S, doc_pk, pages = _pages(settings, b["document"]["doc_id"])
    assert pages[0][2]
    client.app.state.jobs.mode = "off"                   # a turn queues the booklet: look before it is read again
    r = client.post(f"/api/booklets/{b['id']}/pages/1/rotate", json={"revision": 1, "degrees": 90}, headers=H["scanner"])
    assert r.status_code == 200
    _, _, pages = _pages(settings, b["document"]["doc_id"])
    assert pages[0][2] is None


def test_approve_confident_accepts_only_award_rows(client, H, settings):
    e = _exam(client, H, ai=True)
    b = _upload(client, H, e)
    client.post(f"/api/booklets/{b['id']}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{b['id']}/release", headers=H["scanner"]).status_code == 200
    S = make_sessionmaker(make_engine(settings.db_url))
    with S() as s:
        rows = s.query(MachineScore).filter(MachineScore.booklet_id == b["id"]).order_by(MachineScore.id).all()
        for r in rows:
            r.needs_teacher = False
        rows[0].suggestion, rows[1].suggestion = "award", "no_award"
        ids = (rows[0].id, rows[1].id)
        s.commit()
    assert client.post(f"/api/booklets/{b['id']}/approve-confident", headers=H["teacher"]).status_code == 200
    with S() as s:
        assert s.get(MachineScore, ids[0]).status != "open"
        assert s.get(MachineScore, ids[1]).status == "open"
