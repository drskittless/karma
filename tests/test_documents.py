"""Uploaded-document processing, teacher uploads, region suggestions, demo separation and result downloads.
Synthetic PDFs only. The handwriting model is replaced by a stub where orientation logic is tested; the stub's
output is test data, never shown to users."""
from __future__ import annotations

import csv
import io
from dataclasses import replace
from threading import Event

import pytest

from karma_web import demo, processing, reading
from karma_web.api import create_app
from karma_web.db import Document, DocumentPage, make_engine, make_sessionmaker
from tests.test_web_api import (H, client, mark_all, op, ready_booklet, settings, setup_exam,  # noqa: F401
                                signoff, upload_booklet, ws)


def test_admin_uploads_question_paper_and_answer_key_with_document_ids(client, H):
    e = client.post("/api/exams", json={"set_id": "S1", "title": "t", "expected_pages": 4}, headers=H["admin"]).json()
    for who in ("scanner", "teacher"):                     # only the admin uploads official documents
        assert client.post(f"/api/exams/{e['id']}/question-paper",
                           files={"file": ("qp.pdf", demo.question_paper_pdf())}, headers=H[who]).status_code == 403
        assert client.post(f"/api/exams/{e['id']}/scheme-pdf",
                           files={"file": ("k.pdf", demo.scheme_pdf())}, headers=H[who]).status_code == 403
    r = client.post(f"/api/exams/{e['id']}/question-paper", files={"file": ("qp.pdf", demo.question_paper_pdf())},
                    headers=H["admin"])
    assert r.status_code == 200, r.text
    qp = r.json()["document"]
    assert len(qp["doc_id"]) == 32 and qp["kind"] == "question_paper" and qp["pages"] == 1
    r = client.post(f"/api/exams/{e['id']}/scheme-pdf", files={"file": ("key.pdf", demo.scheme_pdf())},
                    headers=H["admin"])
    key = r.json()["document"]
    d = client.get(f"/api/documents/{key['doc_id']}", headers=H["teacher"]).json()
    assert d["status"] == "processed" and d["pages_done"] == 1
    assert d["page_details"][0]["text_source"] == "pdf_text" and "126" in d["page_details"][0]["text"]
    assert "layout detector not run" in d["message"]
    # replacing the answer key supersedes the old record; the exam lists the current one
    key2 = client.post(f"/api/exams/{e['id']}/scheme-pdf", files={"file": ("key2.pdf", demo.scheme_pdf())},
                       headers=H["admin"]).json()["document"]
    ex = client.get(f"/api/exams/{e['id']}", headers=H["teacher"]).json()
    assert ex["documents"]["answer_key"]["doc_id"] == key2["doc_id"] != key["doc_id"]
    docs = client.get(f"/api/exams/{e['id']}/documents", headers=H["teacher"]).json()
    assert [x["superseded"] for x in docs if x["kind"] == "answer_key"] == [True, False]


def test_booklet_upload_is_processed_and_reports_missing_model(client, H):
    e, _ = setup_exam(client, H)
    b = upload_booklet(client, H, e["id"])
    assert b["document"]["kind"] == "answer_booklet" and b["document"]["status"] == "processed"
    assert all(p["processed"] and p["text_source"] == "none" for p in b["pages"])
    msg = b["document"]["message"]
    assert "no reading on 4 page(s)" in msg and "manual transcription" in msg      # reported, not simulated


class _StubModel:
    """Prefers landscape images (so a portrait scan is 'rotated'); page with little ink returns no lines."""
    name = "stub"

    def read(self, img):
        from karma_ml.hwr.recognizers import Reading
        h, w = img.shape[:2]
        if (img < 150).mean() < 0.0005:
            return []
        c = 0.9 if w > h else 0.4
        return [Reading("21. working", c, (10, 10, 200, 40)), Reading("x = 2", c, (10, 60, 200, 90)),
                Reading("22) answer", c, (10, int(h * 0.5), 200, int(h * 0.5) + 30))]


def test_orientation_chosen_per_page_with_majority_for_sparse_pages(client, H, monkeypatch):
    monkeypatch.setattr(processing, "_model", lambda st: (_StubModel(), ""))
    e, _ = setup_exam(client, H)
    b = upload_booklet(client, H, e["id"])
    rot = {p["page_no"]: (p["rotation"], p["rotation_basis"]) for p in b["pages"]}
    assert rot[1][0] == 90 and rot[1][1].startswith("best")
    assert rot[3] == (90, "booklet majority (too little text on page)")             # blank page 3
    p1 = next(p for p in b["pages"] if p["page_no"] == 1)
    assert p1["view_sha"] != p1["sha256"]                                            # derived copy; original kept
    d = client.get(f"/api/documents/{b['document']['doc_id']}", headers=H["teacher"]).json()
    assert [m["number"] for m in d["page_details"][0]["markers"]] == [21, 22]


def test_suggested_regions_need_examiner_acceptance(client, H, monkeypatch):
    monkeypatch.setattr(processing, "_model", lambda st: (_StubModel(), ""))
    e, b = ready_booklet(client, H)
    sug = client.get(f"/api/booklets/{b['id']}/suggestions", headers=H["teacher"]).json()
    p1 = [g for g in sug if g["page_no"] == 1]
    assert [g["question_id"] for g in p1] == ["Q21", "Q22"] and all(g["status"] == "open" for g in p1)
    assert ws(client, H, b["id"])["regions"] == []                                   # nothing applied yet
    w = ws(client, H, b["id"])
    r = client.post(f"/api/suggestions/{p1[0]['id']}/accept", json={"op_id": op(), "expected_revision":
                                                                     w["revisions"]["Q21"], "option_id": "A"},
                    headers=H["teacher"])
    assert r.status_code == 200 and r.json()["regions"][0]["question_id"] == "Q21"
    assert client.post(f"/api/suggestions/{p1[0]['id']}/dismiss", headers=H["teacher"]).status_code == 409
    assert client.post(f"/api/suggestions/{p1[1]['id']}/dismiss", headers=H["teacher"]).json()["status"] == "dismissed"
    assert client.post(f"/api/suggestions/{p1[1]['id']}/dismiss", headers=H["scanner"]).status_code in (403, 409)


def test_demo_exams_hidden_from_operational_lists(client, H):
    client.post("/api/exams", json={"set_id": "REAL-1", "title": "real", "expected_pages": 4}, headers=H["admin"])
    client.post("/api/exams", json={"set_id": "DEMO-1", "title": "demo", "expected_pages": 4, "demo": True},
                headers=H["admin"])
    assert [x["set_id"] for x in client.get("/api/exams", headers=H["teacher"]).json()] == ["REAL-1"]
    assert [x["set_id"] for x in client.get("/api/exams?demo=true", headers=H["teacher"]).json()] == ["DEMO-1"]


def test_result_download_cites_documents_and_justifies_every_step(client, H):
    e, b = ready_booklet(client, H)
    mark_all(client, H, b["id"])
    assert signoff(client, H, b["id"]).status_code == 200
    rep = client.get(f"/api/booklets/{b['id']}/report", headers=H["teacher"]).json()
    assert rep["documents"]["answer_booklet"]["doc_id"] == b["document"]["doc_id"]
    assert rep["documents"]["question_paper"] and rep["documents"]["answer_key"]
    steps = [s for q in rep["questions"] for s in q["steps"]]
    assert steps and all(s["justification"] != "no decision" and "evidence: page" in s["justification"] for s in steps)
    r = client.get(f"/api/booklets/{b['id']}/report/download?format=csv", headers=H["teacher"])
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[1][1] == b["document"]["doc_id"] and rows[-1][:2] == ["TOTAL", rep["total"]]
    assert client.get(f"/api/booklets/{b['id']}/report/download?format=json",
                      headers=H["teacher"]).json()["total"] == rep["total"]


def test_rescan_processes_only_the_new_revision(client, H):
    e, b = ready_booklet(client, H)
    png = client.get(f"/api/files/{b['pages'][0]['sha256']}", headers=H["teacher"]).content
    client.post(f"/api/booklets/{b['id']}/pages/2/rescan", data={"reason": "skewed scan"},
                files={"file": ("p.png", png)}, headers=H["scanner"])
    d = client.get(f"/api/documents/{b['document']['doc_id']}", headers=H["teacher"]).json()
    assert sorted((p["page_no"], p["revision"]) for p in d["page_details"]) == [(1, 1), (2, 1), (2, 2), (3, 1), (4, 1)]


def test_interrupted_processing_resumes_after_restart(client, H, settings):
    e, _ = setup_exam(client, H)
    b = upload_booklet(client, H, e["id"])
    S = make_sessionmaker(make_engine(settings.db_url))
    with S() as s:                                       # simulate a crash after page 1
        d = s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one()
        s.query(DocumentPage).filter(DocumentPage.document_id == d.id, DocumentPage.page_no > 1).delete()
        d.status, d.pages_done = "processing", 1
        s.commit()
    app2 = create_app(settings)                          # restart: processing -> queued
    with S() as s:
        d = s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one()
        assert d.status == "queued"
        processing.process_document(S, settings, d.id)
        s.refresh(d)
        assert d.status == "processed" and d.pages_done == 4
    assert app2 is not None


def test_maths_isolates_bad_crop_and_caps_retries(client, H, settings, monkeypatch):
    from karma_ml.hwr.recognizers import Reading
    from karma_web.state import WRITE_LOCK

    class Stub:
        calls = []
        fixed = False

        def read_lines(self, img, boxes):
            assert WRITE_LOCK.acquire(blocking=False)
            WRITE_LOCK.release()
            ys = tuple(round(y / img.shape[0], 1) for _, y, _, _ in boxes)
            self.calls.append(ys)
            if not self.fixed and any(y in (0.1, 0.4) for y in ys):
                raise RuntimeError("bad crop")
            return [Reading("x = 2", .9, box, .8) for box in boxes]

    stub = Stub()
    e, _ = setup_exam(client, H)
    assert client.put(f"/api/exams/{e['id']}", json={"subject": "Mathematics"}, headers=H["admin"]).is_success
    b = upload_booklet(client, H, e["id"])
    settings = replace(settings, maths_model="stub-crop")
    monkeypatch.setattr(processing, "_maths_model", lambda _: (stub, settings.maths_model))
    monkeypatch.setattr(processing, "content_boxes", lambda p, _: [
        [0.3, y, 0.3, 0.02] for y in {1: (0.2, 0.4), 2: (0.6,), 3: (0.1,), 4: ()}[p.page_no]])
    sessions = make_sessionmaker(make_engine(settings.db_url))
    with sessions() as s:
        pk = s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one().id
        for page in s.query(DocumentPage).filter_by(document_id=pk):
            page.maths_lines = None
        s.commit()

    processing.process_document(sessions, settings, pk)
    with sessions() as s:
        p1, p2, p3, p4 = s.query(DocumentPage).filter_by(document_id=pk).order_by(DocumentPage.page_no).all()
        assert len(p1.maths_lines) == len(p2.maths_lines) == 1
        assert p1.maths_attempts == p2.maths_attempts == 0
        assert p3.maths_lines is None and p3.maths_attempts == 1 and p4.maths_lines == []
    assert stub.calls == [(0.2, 0.4), (0.2,), (0.4,), (0.6,), (0.1,)]

    for _ in range(processing.MATHS_MAX_ATTEMPTS):
        # Each call uses a new session and reloads the previous attempt from storage.
        processing.process_document(sessions, settings, pk)
    with sessions() as s:
        assert not processing._missing_pages(s, s.get(Document, pk), settings)
    assert stub.calls[4:] == [(0.1,)] * processing.MATHS_MAX_ATTEMPTS
    events = client.get("/api/audit?limit=2000", headers=H["admin"]).json()["entries"]
    assert sum(event["action"] == "maths_reading_failed" for event in events) == 1 + processing.MATHS_MAX_ATTEMPTS

    assert client.post(f"/api/booklets/{b['id']}/pages/3/rotate", json={"revision": 1, "degrees": 90},
                       headers=H["scanner"]).is_success
    stub.fixed = True
    processing.process_document(sessions, settings, pk)
    with sessions() as s:
        page = s.query(DocumentPage).filter_by(document_id=pk, page_no=3).one()
        assert len(page.maths_lines) == 1 and page.maths_attempts == 0


def test_inference_times_out_and_recovers_without_overlap():
    started, release = Event(), Event()

    def slow():
        started.set()
        release.wait(5)
        return "late"

    try:
        with pytest.raises(reading.ReadingTimedOut):
            reading.run_inference("stub-timeout", slow, timeout=0.15)
        assert started.is_set()
        with pytest.raises(reading.ReadingBusy):
            reading.run_inference("stub-timeout", pytest.fail, "overlapping model call", timeout=0.05)
    finally:
        release.set()
    assert reading.run_inference("stub-timeout", str, "recovered", timeout=2) == "recovered"


def test_pdf_rendering_is_safe_from_concurrent_threads():
    """Regression: an upload rendered while the background job rendered crashed PDFium (access violation)."""
    from concurrent.futures import ThreadPoolExecutor
    from karma_web import pdfs
    data = demo.booklet_pdf("BKX")
    with ThreadPoolExecutor(6) as ex:
        results = list(ex.map(lambda _: len(pdfs.render_pages(data, 60)), range(12)))
    assert results == [4] * 12


def test_admin_closes_and_reopens_an_exam(client, H):
    from tests.test_web_api import region
    e, b = ready_booklet(client, H)
    eid = e["id"]
    assert client.post(f"/api/exams/{eid}/close", json={"reason": "checking finished"}, headers=H["teacher"]).status_code == 403
    r = client.post(f"/api/exams/{eid}/close", json={"reason": "checking finished"}, headers=H["admin"])
    assert r.status_code == 200 and r.json()["closed"] and r.json()["closed_reason"] == "checking finished"
    # everything that changes the exam is refused; reading stays possible
    assert region(client, H, b["id"], "Q21", "A").status_code == 409
    assert client.post(f"/api/exams/{eid}/booklets", data={"booklet_id": "BK0009"},
                       files={"file": ("b.pdf", demo.booklet_pdf("BK0009"))}, headers=H["scanner"]).status_code == 409
    assert client.post(f"/api/exams/{eid}/scheme-pdf", files={"file": ("k.pdf", demo.scheme_pdf())},
                       headers=H["admin"]).status_code == 409
    assert client.get(f"/api/booklets/{b['id']}/workspace", headers=H["teacher"]).status_code == 200
    assert [x["closed"] for x in client.get("/api/exams", headers=H["admin"]).json()] == [True]
    assert client.post(f"/api/exams/{eid}/reopen", json={"reason": "late re-check"}, headers=H["admin"]).json()["closed"] is False
    assert region(client, H, b["id"], "Q21", "A").status_code == 200
    acts = [x["action"] for x in client.get("/api/audit?limit=2000", headers=H["admin"]).json()["entries"]]
    assert "exam_closed" in acts and "exam_reopened" in acts
