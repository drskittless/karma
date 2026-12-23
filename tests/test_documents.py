"""Uploaded-document processing, teacher uploads, region suggestions, demo separation and result downloads.
Synthetic PDFs only. The handwriting model is replaced by a stub where orientation logic is tested; the stub's
output is test data, never shown to users."""
from __future__ import annotations

import asyncio
import csv
import io
import multiprocessing
import os
import signal
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import replace
from threading import Event, Timer, current_thread

import pytest
from alembic import command
from fastapi.testclient import TestClient

from karma_web import demo, jobs, processing, reading
from karma_web.api import create_app
from karma_web.db import Document, DocumentJob, DocumentPage, make_engine, make_sessionmaker
from karma_web.jobs import MAX_ATTEMPTS, Jobs, _worker_lock
from karma_web.migrate import _config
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
    command.downgrade(_config(settings.db_url), "-1")
    with S() as s:                                       # legacy worker crashed after page 1
        d = s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one()
        s.query(DocumentPage).filter(DocumentPage.document_id == d.id, DocumentPage.page_no > 1).delete()
        d.status, d.pages_done = "processing", 1
        s.commit()
    app2 = create_app(settings)                          # migration backfills interrupted work
    with S() as s:
        d = s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one()
        assert d.status == "queued"
        assert s.get(DocumentJob, d.id) is not None
        assert app2.state.jobs.run_one() is True
        s.refresh(d)
        assert d.status == "processed" and d.pages_done == 4
        assert s.get(DocumentJob, d.id) is None


def _interrupt_worker(settings):
    processing.process_document = lambda *_: os._exit(7)
    Jobs(make_sessionmaker(make_engine(settings.db_url)), settings).run_one()


def test_abandoned_job_retries_and_exhausts_budget(client, H, settings, monkeypatch):
    e = client.post("/api/exams", json={"set_id": "JOBS", "title": "Jobs", "expected_pages": 1},
                    headers=H["admin"]).json()
    app = create_app(replace(settings, job_mode="off"))
    with TestClient(app) as off:
        r = off.post(f"/api/exams/{e['id']}/question-paper", files={"file": ("qp.pdf", demo.question_paper_pdf())},
                     headers=H["admin"])
        assert r.json()["document"]["status"] == "queued"
    for attempt in range(1, MAX_ATTEMPTS + 1):                  # a worker that dies on its own uses an attempt
        worker = multiprocessing.get_context("spawn").Process(target=_interrupt_worker, args=(settings,))
        worker.start()
        try:
            worker.join(20)
            assert worker.exitcode == 7
        finally:
            if worker.is_alive():
                worker.kill()
                worker.join()
            worker.close()
        with app.state.sessions() as s:
            job = s.query(DocumentJob).one()
            assert job.running and job.attempts == attempt
            pk = job.document_id
    assert app.state.jobs.run_one() is True
    with app.state.sessions() as s:
        assert s.get(DocumentJob, pk) is None
        d = s.get(Document, pk)
        assert (d.status, d.message) == ("failed", "document worker interrupted too many times")
    assert app.state.jobs.run_one() is False

    def fails(*_):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(processing, "process_document", fails)
    with app.state.sessions.begin() as s:                       # an error that escapes processing is retried too
        jobs.enqueue(s, s.get(Document, pk))
    assert app.state.jobs.run_one() is True
    with app.state.sessions() as s:
        job, d = s.get(DocumentJob, pk), s.get(Document, pk)
        assert (job.attempts, job.running, d.status) == (1, False, "queued")


def test_committed_success_survives_worker_exit_before_ack(client, H, settings):
    e, _ = setup_exam(client, H)
    jobs = client.app.state.jobs
    with jobs.Sessions.begin() as s:
        d = s.query(Document).filter_by(exam_id=e["id"], kind="question_paper").one()
        assert d.status == "processed"
        pk, message = d.id, d.message
        s.add(DocumentJob(document_id=pk, attempts=MAX_ATTEMPTS, running=True))
    assert jobs.run_one() is True
    with jobs.Sessions() as s:
        d = s.get(Document, pk)
        assert (d.status, d.message) == ("processed", message)
        assert s.get(DocumentJob, pk) is None


def test_worker_does_not_duplicate_a_claim_or_drop_a_rescan(client, H, settings, monkeypatch):
    e, b = ready_booklet(client, H)
    scan = client.get(f"/api/files/{b['pages'][0]['sha256']}", headers=H["teacher"]).content
    app = create_app(replace(settings, job_mode="off"))
    with TestClient(app) as off:
        url = f"/api/booklets/{b['id']}/pages/2/rescan"

        def rescan():
            assert off.post(url, data={"reason": "skewed scan"}, files={"file": ("p.png", scan)},
                            headers=H["scanner"]).status_code == 200

        rescan()
        entered, release = Event(), Event()
        real_process = processing.process_document

        def paused_process(*args):
            real_process(*args)
            entered.set()
            assert release.wait(10)

        with ThreadPoolExecutor(max_workers=1) as pool:
            monkeypatch.setattr(processing, "process_document", paused_process)
            done = pool.submit(app.state.jobs.run_one)
            try:
                assert entered.wait(10)
                assert Jobs(app.state.sessions, settings).run_one() is None
                rescan()
            finally:
                release.set()
            assert done.result(10) is True
        monkeypatch.setattr(processing, "process_document", real_process)
        assert app.state.jobs.run_one() is True
        assert app.state.jobs.run_one() is False
        d = off.get(f"/api/documents/{b['document']['doc_id']}", headers=H["teacher"]).json()
        assert d["status"] == "processed"
        assert sorted(p["revision"] for p in d["page_details"] if p["page_no"] == 2) == [1, 2, 3]


def test_background_process_runs_queued_upload(client, H, settings):
    e = client.post("/api/exams", json={"set_id": "BG", "title": "Jobs", "expected_pages": 1},
                    headers=H["admin"]).json()
    app = create_app(replace(settings, job_mode="process"))
    with TestClient(app) as worker:
        r = worker.post(f"/api/exams/{e['id']}/question-paper", files={"file": ("qp.pdf", demo.question_paper_pdf())},
                        headers=H["admin"])
        doc_id = r.json()["document"]["doc_id"]
        deadline = time.monotonic() + 15
        while True:
            d = worker.get(f"/api/documents/{doc_id}", headers=H["admin"]).json()
            if d["status"] in ("processed", "failed") or time.monotonic() >= deadline:
                break
            time.sleep(0.1)
        assert d["status"] == "processed" and d["pages_done"] == 1


def test_maths_isolates_bad_crop_and_caps_retries(client, H, settings, monkeypatch):
    from karma_ml.hwr.recognizers import Reading
    from karma_web.state import WRITE_LOCK

    class Stub:
        calls = []
        fixed = False

        def read_lines(self, img, boxes):
            write_probe(settings)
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
        assert p1.maths_incomplete and not p2.maths_incomplete          # one of page 1's two lines was lost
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
        assert len(page.maths_lines) == 1 and page.maths_attempts == 0 and not page.maths_incomplete


def test_inference_times_out_and_recovers_without_overlap():
    started, release = Event(), Event()

    def slow():
        started.set()
        release.wait(5)
        return "late"

    try:
        with pytest.raises(reading.ReadingTimedOut):
            reading.run_inference("stub-timeout", slow, timeout=0.5)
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


@pytest.fixture
def slow_reader(monkeypatch):
    """Register a stub reader "slow" with the given load and read times and limits; returns a region read."""
    from PIL import Image
    from karma_ml.hwr.recognizers import RECOGNISERS, Reading
    png = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(png, "PNG")

    def make(load=0.0, read=0.0, wait=2.0, limit=2.0):
        class Slow:
            def __init__(self, threads=1):
                time.sleep(load)

            def read(self, img):
                time.sleep(read)
                return [Reading("x", .9, (1, 1, 9, 9))]

        monkeypatch.setitem(RECOGNISERS, "slow", Slow)
        for name in ("_models", "_errors", "_busy", "_workers"):
            monkeypatch.setattr(reading, name, {}, raising=False)
        monkeypatch.setattr(reading, "INFERENCE_TIMEOUT_S", wait)
        monkeypatch.setattr(reading, "READ_TIMEOUT_S", limit, raising=False)
        return lambda: reading.read_region(png.getvalue(), (0, 0, 1, 1), "slow")

    return make


def test_region_read_limits_loading_and_reading_separately(slow_reader):
    assert slow_reader(load=0.7, wait=0.3, limit=0.5)()["text"] == "x"
    with pytest.raises(reading.ReadingTimedOut):
        slow_reader(read=0.6, limit=0.2)()


@pytest.mark.parametrize("held, error", [(0.5, None), (1.5, reading.ReadingBusy)])
def test_region_read_waits_for_a_busy_model_separately(slow_reader, held, error):
    read = slow_reader(read=0.3, wait=1.0, limit=0.6)             # wait + read is over the read limit
    reading._model("slow")                                         # loaded, so only the read waits
    holder = reading.inference("slow")
    holder.__enter__()
    timer = Timer(held, holder.__exit__, (None, None, None))
    timer.start()
    try:
        if error:
            with pytest.raises(error):
                read()
        else:
            assert read()["text"] == "x"
    finally:
        timer.join()


def test_temporary_ocr_failure_leaves_pages_unsaved(client, H, settings, monkeypatch):
    from karma_ml.hwr.recognizers import Reading

    class Flaky:
        name, calls, fail_at = "stub", 0, 4                       # call 4: first angle of page 2

        def read(self, img):
            self.calls += 1
            if self.calls == self.fail_at:
                raise reading.ReadingTimedOut("slow page")
            return [Reading("x = 2", .9, (10, 10, 60, 40))] * 3

    def busy(name):
        raise reading.ReadingBusy("loading elsewhere")

    e, _ = setup_exam(client, H)
    b = upload_booklet(client, H, e["id"])
    sessions = make_sessionmaker(make_engine(settings.db_url))
    with sessions() as s:
        pk = s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one().id
    monkeypatch.setattr(processing.pdfs, "page_texts", lambda _: ["", "", "", "printed text layer " * 3])
    monkeypatch.setattr(reading, "_busy", {})
    model = Flaky()

    def run(load):
        monkeypatch.setattr(reading, "_model", load)
        processing.process_document(sessions, replace(settings, hwr_model="stub"), pk)
        with sessions() as s:
            rows = s.query(DocumentPage).filter_by(document_id=pk).all()
            return s.get(Document, pk).status, {p.page_no: p.text_source for p in rows}

    for load, kept in ((busy, {4: "pdf_text"}), (lambda _: model, {1: "model:stub", 4: "pdf_text"})):
        with sessions() as s:                                      # start again with every page unread
            s.query(DocumentPage).filter_by(document_id=pk).delete()
            s.get(Document, pk).status, model.calls = "queued", 0
            s.commit()
        assert run(load) == ("failed", kept)
    assert model.calls == 4                                        # not called again after the failure
    model.calls, model.fail_at = 0, 0
    assert run(lambda _: model) == ("processed", {**dict.fromkeys((1, 2, 3), "model:stub"), 4: "pdf_text"})
    assert model.calls == 6                                        # only pages 2 and 3


class _Crops:
    """Batch reading fails; line by line, the second line raises `error` while it is set."""
    name = "stub-crop"
    error = None

    def read_lines(self, img, boxes):
        from karma_ml.hwr.recognizers import Reading
        if len(boxes) > 1:
            raise RuntimeError("batch failed")
        if self.error and boxes[0][1] > img.shape[0] * 0.3:
            raise self.error("second line")
        return [Reading("x = 2", .9, boxes[0], .8)]


def test_maths_attempts_and_interrupted_pages(client, H, settings, monkeypatch):
    busy, late, missing = reading.ReadingBusy, reading.ReadingTimedOut, reading.ReadingUnavailable
    e, _ = setup_exam(client, H)
    assert client.put(f"/api/exams/{e['id']}", json={"subject": "Mathematics"}, headers=H["admin"]).is_success
    b = upload_booklet(client, H, e["id"])
    settings = replace(settings, maths_model="stub-crop")
    model, no_model = _Crops(), None

    def load(st):
        if no_model:
            raise no_model("not loaded")
        return model, st.maths_model

    monkeypatch.setattr(processing, "_maths_model", load)
    monkeypatch.setattr(processing, "content_boxes",               # two answer lines, on page 1 only
                        lambda p, _: [[0.3, y, 0.3, 0.02] for y in (0.2, 0.4)] if p.page_no == 1 else [])
    sessions = make_sessionmaker(make_engine(settings.db_url))
    with sessions() as s:
        pk = s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one().id

    def run(attempts=None):
        """Process once (first making page 1 unread with `attempts` used); returns (lines stored, attempts)."""
        for process in (False, True):
            if process:
                processing.process_document(sessions, settings, pk)
            with sessions() as s:
                p = s.query(DocumentPage).filter_by(document_id=pk, page_no=1).one()
                if not process and attempts is not None:
                    p.maths_lines, p.maths_attempts = None, attempts
                    s.commit()
        return None if p.maths_lines is None else len(p.maths_lines), p.maths_attempts

    for no_model in (busy, missing):
        assert run(0) == (None, 0)
        for _ in range(processing.MATHS_MAX_ATTEMPTS):
            assert run() == (None, 0)
    no_model = late
    assert run() == (None, 0)                                      # a load that times out reads nothing: not counted
    no_model = None
    assert run() == (2, 0)

    monkeypatch.setattr(processing, "JOB_WAIT_S", 4.0)             # waiting and loading each have this long
    monkeypatch.setattr(processing, "_maths_model", lambda st: (time.sleep(2.5), load(st))[1])
    holder = reading.inference("stub-crop")
    holder.__enter__()
    timer = Timer(2.5, holder.__exit__, (None, None, None))
    timer.start()
    try:
        assert run(0) == (2, 0)
    finally:
        timer.join()
    monkeypatch.setattr(processing, "_maths_model", load)
    monkeypatch.setattr(processing, "JOB_WAIT_S", 600.0)

    last = processing.MATHS_MAX_ATTEMPTS - 1
    for error, used, after in ((busy, 0, (None, 0)), (late, 0, (None, 1)), (busy, last, (None, last)),
                               (late, last, (1, 0))):               # last counted attempt: keep what was read
        model.error = error
        assert run(used) == after
        model.error = None
        assert run() == ((2, 0) if after[0] is None else after)


def test_each_model_is_loaded_and_read_on_one_long_lived_thread(slow_reader, monkeypatch):
    from karma_ml.hwr.recognizers import RECOGNISERS
    read, seen = slow_reader(), []

    class Recorded(RECOGNISERS["slow"]):
        def __init__(self, threads=1):
            seen.append(current_thread())

        def read(self, img):
            seen.append(current_thread())
            return super().read(img)

    monkeypatch.setitem(RECOGNISERS, "slow", Recorded)
    for _ in range(3):
        read()
    other = reading.run_inference("other", current_thread)
    assert len(seen) == 4 and len(set(seen)) == 1
    assert seen[0].daemon and seen[0].is_alive() and other is not seen[0]


def test_inference_worker_survives_errors_and_stuck_calls(monkeypatch):
    for name in ("_busy", "_workers"):
        monkeypatch.setattr(reading, name, {}, raising=False)
    release = Event()
    worker = reading.run_inference("w", current_thread)
    with pytest.raises(ZeroDivisionError):
        reading.run_inference("w", lambda: 1 / 0)
    assert reading.run_inference("w", current_thread) is worker
    try:
        with pytest.raises(reading.ReadingTimedOut):
            reading.run_inference("w", release.wait, 5, timeout=0.1)
        with pytest.raises(reading.ReadingBusy):
            reading.run_inference("w", pytest.fail, "overlapping model call", timeout=0.05)
    finally:
        release.set()
    assert reading.run_inference("w", current_thread, timeout=2) is worker
    with pytest.raises(reading.ReadingBusy):                       # a nested call cannot deadlock: its wait is bounded
        reading.run_inference("w", lambda: reading.run_inference("w", str, timeout=0.05), timeout=2)


def test_a_dead_inference_worker_is_replaced(monkeypatch):
    from threading import Thread
    dead = Thread(target=int)
    dead.start()
    dead.join()
    monkeypatch.setattr(reading, "_busy", {})
    monkeypatch.setattr(reading, "_workers", {"w": (dead, None)}, raising=False)
    assert reading.run_inference("w", current_thread, timeout=2).is_alive()


@pytest.mark.parametrize("fails", [False, True])
def test_idle_worker_keeps_nothing_of_a_finished_call(fails):
    import gc
    import weakref

    class Image:
        pass

    def use(img):
        if fails:
            raise ValueError("bad image")
        return Image()

    image = Image()
    refs = [weakref.ref(image)]
    gc.disable()                                                   # reference counting alone must free it
    try:
        try:
            refs.append(weakref.ref(reading.run_inference("w-refs", use, image)))
        except ValueError:
            pass
        del image
        end = time.monotonic() + 2
        while any(r() for r in refs) and time.monotonic() < end:
            time.sleep(0.01)
        assert not any(r() for r in refs)
    finally:
        gc.enable()


def test_text_model_load_does_not_share_the_busy_wait(monkeypatch, settings):
    monkeypatch.setattr(reading, "_busy", {})
    monkeypatch.setattr(reading, "_model", lambda name: time.sleep(2.5) or "model")
    monkeypatch.setattr(processing, "JOB_WAIT_S", 4.0)
    holder = reading.inference("stub-load")
    holder.__enter__()
    timer = Timer(2.5, holder.__exit__, (None, None, None))
    timer.start()
    try:
        assert processing._model(replace(settings, hwr_model="stub-load")) == ("model", "")
    finally:
        timer.join()


def write_probe(settings):
    """Raise "database is locked" if any connection holds a SQLite write transaction."""
    conn = sqlite3.connect(settings.app_dir / "karma.db", timeout=0.1, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("ROLLBACK")
    finally:
        conn.close()


def held_work(settings, *args):
    """Worker process entry for tests: while the `hold` file exists, stop reading once the newest booklet has two
    stored pages."""
    stored = ("SELECT count(*) FROM document_pages WHERE document_id = "
              "(SELECT max(id) FROM documents WHERE kind = 'answer_booklet')")

    class Held(_StubModel):
        def read(self, img):
            hold = settings.app_dir / "hold"
            conn = sqlite3.connect(settings.app_dir / "karma.db")
            try:
                pages = conn.execute(stored).fetchone()[0]
            finally:
                conn.close()
            if pages >= 2 and hold.exists():
                (settings.app_dir / "entered").touch()
                while hold.exists():
                    time.sleep(0.05)
            return super().read(img)

    model = Held()
    processing._model = lambda _: (model, "")
    jobs._work(settings, *args)


def wait_for(check, seconds=20):
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def queued_booklet(client, H, settings):
    """A booklet whose document job is waiting: uploaded through an app that runs no jobs."""
    e, _ = setup_exam(client, H)
    off = create_app(replace(settings, job_mode="off"))
    with TestClient(off) as c:
        b = upload_booklet(c, H, e["id"])
    with off.state.sessions() as s:
        return off, s.query(Document).filter_by(doc_id=b["document"]["doc_id"]).one().id


def job_state(app, pk):
    with app.state.sessions() as s:
        job, d = s.get(DocumentJob, pk), s.get(Document, pk)
        pages = s.query(DocumentPage).filter_by(document_id=pk).count()
        return None if job is None else (job.attempts, job.running, job.rerun), d.status, pages


def test_clean_restarts_refund_the_attempt_and_keep_read_pages(client, H, settings, monkeypatch):
    off, pk = queued_booklet(client, H, settings)
    monkeypatch.setattr(jobs, "_work", held_work)
    hold, entered = settings.app_dir / "hold", settings.app_dir / "entered"
    hold.touch()
    for _ in range(MAX_ATTEMPTS):
        entered.unlink(missing_ok=True)
        with TestClient(create_app(replace(settings, job_mode="process"))):
            wait_for(entered.exists)
            assert job_state(off, pk) == ((1, True, False), "processing", 2)
        assert job_state(off, pk) == ((0, False, False), "queued", 2)
    hold.unlink()
    with TestClient(create_app(replace(settings, job_mode="process"))):
        wait_for(lambda: job_state(off, pk)[0] is None)
    assert job_state(off, pk) == (None, "processed", 4)


class _Worker:
    """A stand-in for the supervised process."""
    pid = 1

    def __init__(self, alive):
        self.alive = alive

    def is_alive(self):
        return self.alive

    def terminate(self):
        self.alive = False

    def join(self, timeout=None):
        pass

    def close(self):
        pass


class _Claim:
    def __init__(self, value):
        self.value = value


def test_shutdown_refunds_only_its_own_live_claim(client, H, settings):
    off, pk = queued_booklet(client, H, settings)
    q = off.state.jobs

    def stop(alive=True, claimed=pk, attempts=2, rerun=False):
        with off.state.sessions.begin() as s:
            job = s.get(DocumentJob, pk)
            job.attempts, job.running, job.rerun = attempts, True, rerun
            s.get(Document, pk).status = "processing"
        q._stop(_Worker(alive), _Claim(claimed))
        return job_state(off, pk)[:2]

    assert stop(alive=False) == ((2, True, False), "processing")         # it died on its own: the attempt counts
    assert stop(claimed=0) == ((2, True, False), "processing")           # this worker had claimed nothing
    with _worker_lock(q.lock_path) as acquired:                          # another server's worker is running
        assert acquired
        assert stop() == ((2, True, False), "processing")
    assert stop(rerun=True) == ((1, False, True), "queued")              # the pending rescan survives
    assert stop(attempts=0) == ((0, False, False), "queued")


@pytest.mark.parametrize("name", ["SIGINT", "SIGBREAK"])
def test_worker_leaves_ctrl_c_to_the_supervisor(settings, monkeypatch, name):
    if not hasattr(signal, name):
        pytest.skip(f"{name} is Windows only")
    class Parent:
        alive = iter((True, False))

        def is_alive(self):
            return next(self.alive)

    interrupted = []

    def run_one(self):
        if signal.getsignal(getattr(signal, name)) is not signal.SIG_IGN:   # the default Ctrl+Break ends the process
            pytest.fail(f"{name} would stop the worker")
        signal.raise_signal(getattr(signal, name))
        interrupted.append(False)
        return True

    monkeypatch.setattr(multiprocessing, "parent_process", Parent)
    monkeypatch.setattr(Jobs, "run_one", run_one)
    previous = {n: signal.getsignal(getattr(signal, n)) for n in ("SIGINT", "SIGBREAK") if hasattr(signal, n)}
    try:
        jobs._work(settings)
    finally:
        for n, handler in previous.items():
            signal.signal(getattr(signal, n), handler)
    assert interrupted == [False]


def test_busy_reader_retries_are_bounded_and_keep_read_pages(client, H, settings, monkeypatch):
    off, pk = queued_booklet(client, H, settings)
    calls, broken = [], [True]

    class Busy(_StubModel):
        def read(self, img):
            calls.append(1)
            if broken and len(calls) > 3:                            # page 1 is read, then the reader stays busy
                raise reading.ReadingBusy("synthetic busy reader")
            return super().read(img)

    monkeypatch.setattr(processing, "_model", lambda _: (Busy(), ""))
    q = off.state.jobs
    runs = 0
    while q.run_one():
        runs += 1
        assert runs <= MAX_ATTEMPTS
    assert runs == MAX_ATTEMPTS and len(calls) == 3 + MAX_ATTEMPTS      # page 1 was read once
    assert job_state(off, pk) == (None, "failed", 1)
    with off.state.sessions() as s:
        d = s.get(Document, pk)
        assert "ReadingBusy" in d.message
        doc_id = d.doc_id
    with TestClient(off) as c:
        assert c.post(f"/api/documents/{doc_id}/process", headers=H["scanner"]).status_code == 200
    assert job_state(off, pk) == ((0, False, False), "queued", 1)
    broken.clear()
    assert q.run_one() is True
    assert job_state(off, pk) == (None, "processed", 4)


@pytest.mark.parametrize("request_again", ["rescan", "process"])
def test_new_work_on_a_waiting_job_gets_a_new_retry_budget(client, H, settings, monkeypatch, request_again):
    off, pk = queued_booklet(client, H, settings)

    def fails(*_):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(processing, "process_document", fails)
    q = off.state.jobs
    for _ in range(MAX_ATTEMPTS - 1):
        assert q.run_one() is True
    assert job_state(off, pk)[0] == (MAX_ATTEMPTS - 1, False, False)
    with off.state.sessions() as s:
        d = s.get(Document, pk)
        bid, doc_id = d.booklet_pk, d.doc_id
    scan = client.get(f"/api/booklets/{bid}", headers=H["teacher"]).json()["pages"][1]["sha256"]
    png = client.get(f"/api/files/{scan}", headers=H["teacher"]).content
    with TestClient(off) as c:
        if request_again == "rescan":
            r = c.post(f"/api/booklets/{bid}/pages/2/rescan", data={"reason": "skewed scan"},
                       files={"file": ("p.png", png)}, headers=H["scanner"])
        else:
            r = c.post(f"/api/documents/{doc_id}/process", headers=H["scanner"])
    assert r.status_code == 200, r.text
    assert job_state(off, pk)[0] == (0, False, False)
    for _ in range(MAX_ATTEMPTS - 1):
        assert q.run_one() is True
        assert job_state(off, pk)[1] == "queued"
    assert q.run_one() is True
    assert job_state(off, pk)[:2] == (None, "failed")
    assert q.run_one() is False


def test_no_write_transaction_during_reading_or_between_majority_pages(client, H, settings, monkeypatch):
    off, pk = queued_booklet(client, H, settings)
    reads = []

    class OnePageDecides(_StubModel):
        def read(self, img):
            write_probe(settings)                                     # no write transaction during inference
            reads.append(1)
            return super().read(img) if len(reads) <= 3 else []

    png = processing._png

    def probed_png(img):
        write_probe(settings)                                         # nor kept open across the sparse pages
        return png(img)

    monkeypatch.setattr(processing, "_model", lambda _: (OnePageDecides(), ""))
    monkeypatch.setattr(processing, "_png", probed_png)
    assert off.state.jobs.run_one() is True
    with off.state.sessions() as s:
        assert s.get(Document, pk).status == "processed", s.get(Document, pk).message
        assert [p.rotation for p in s.query(DocumentPage).filter_by(document_id=pk)] == [90] * 4


def test_api_write_waits_for_another_process_to_commit(client, H, settings):
    conn = sqlite3.connect(settings.app_dir / "karma.db", isolation_level=None, check_same_thread=False)
    conn.execute("BEGIN IMMEDIATE")
    timer = Timer(0.5, conn.execute, ("COMMIT",))
    timer.start()
    try:
        r = client.post("/api/exams", json={"set_id": "WAIT", "title": "t", "expected_pages": 1}, headers=H["admin"])
        assert r.status_code == 200, r.text
    finally:
        timer.join()
        conn.close()


class _Process:
    """A stand-in for a spawned worker: start() runs `starts`; alive for `lives` seconds afterwards."""
    pid = exitcode = None

    def __init__(self, starts, lives):
        self.starts, self.lives = starts, lives

    def start(self):
        self.starts()
        self.pid, self.began = 1, time.monotonic()

    def is_alive(self):
        return self.pid is not None and time.monotonic() - self.began < self.lives

    def terminate(self):
        self.lives = 0

    def join(self, timeout=None):
        pass

    def close(self):
        pass


def supervise(monkeypatch, settings, until, *, lives=60.0, fail=0, seconds=3.0, **constants):
    """Run the supervisor with fake processes until `until(start times)` or the time is up, then cancel it.
    Returns (start times, how long cancelling took)."""
    starts = []

    def starting():
        starts.append(time.monotonic())
        if len(starts) <= fail:
            raise OSError(1455, "synthetic: the paging file is too small")

    class Context:
        def RawValue(self, *_):
            return _Claim(0)

        def Process(self, **_):
            return _Process(starting, lives)

    for name, value in {"POLL_SECONDS": 0.01, **constants}.items():
        monkeypatch.setattr(jobs, name, value, raising=False)
    monkeypatch.setattr(multiprocessing, "get_context", lambda _: Context())
    q = Jobs(None, settings)

    async def run():
        task = asyncio.create_task(q._supervise())
        deadline = time.monotonic() + seconds
        while not until(starts) and not task.done() and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        began = time.monotonic()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        return time.monotonic() - began

    return starts, asyncio.run(run())


def test_supervisor_survives_a_worker_that_cannot_start(settings, monkeypatch, caplog):
    starts, _ = supervise(monkeypatch, settings, lambda t: len(t) == 3, fail=2, RETRY_SECONDS=0.05)
    assert len(starts) == 3 and "could not start" in caplog.text


def test_supervisor_backs_off_from_workers_that_die_at_once(settings, monkeypatch):
    starts, _ = supervise(monkeypatch, settings, lambda t: len(t) == 4, lives=0, RETRY_SECONDS=0.1)
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    assert len(gaps) == 3 and gaps[0] >= 0.09 and gaps[1] >= 0.18 and gaps[2] >= 0.36, gaps


def test_supervisor_restarts_a_healthy_worker_quickly(settings, monkeypatch):
    starts, _ = supervise(monkeypatch, settings, lambda t: len(t) == 3, lives=0.1, seconds=2.0,
                          HEALTHY_SECONDS=0.05, RETRY_SECONDS=30.0)
    assert len(starts) == 3


def test_supervisor_stops_promptly_while_waiting_to_retry(settings, monkeypatch):
    starts, took = supervise(monkeypatch, settings, lambda t: bool(t), fail=99, RETRY_SECONDS=30.0)
    assert len(starts) == 1 and took < 1
    jobs.Jobs(None, settings)._stop(_Process(lambda: None, 0), _Claim(0))        # one that never started


def test_sqlite_connections_wait_30_seconds_for_a_writer(settings):
    engine = make_engine(settings.db_url)
    try:
        with engine.connect() as c:
            assert c.exec_driver_sql("PRAGMA busy_timeout").scalar() == 30_000
    finally:
        engine.dispose()
