"""Background auto-marking and the choice of marker (issue #20). Fakes only; no real models."""
import sqlite3
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select

from karma.contracts.fake import FakeMarkingService
from karma.marking.workspace import AUTO_MARK_ACTOR, Conflict, Workspace
from karma_web import autoscore, demo, jobs, processing, reading, workspace_ops
from karma_web.api import create_app
from karma_web.config import Settings
from karma_web.db import AuditRow, Booklet, Document, DocumentJob, DocumentPage, Exam, Operation, Region
from karma_web.marking_queue import MarkingQueue
from karma_web.state import WRITE_LOCK, load
from tests.test_auto_mark import _result, _toggle
from tests.test_documents import held_work, wait_for, write_probe
from tests.test_web_api import H, client, h, ready_booklet, region, settings, signoff, step, upload_booklet, ws  # noqa: F401


class Marker:
    """Scripted service: can hold inside mark() until released, raise given errors first, or run a hook."""

    def __init__(self, *errors, hold=False, hook=None):
        self.errors, self.hook, self.calls = list(errors), hook, []
        self.started, self.release = threading.Event(), threading.Event()
        if not hold:
            self.release.set()

    def mark(self, req):
        assert not WRITE_LOCK._is_owned()
        self.calls.append(req.question_id)
        self.started.set()
        assert self.release.wait(10)
        if self.errors:
            raise self.errors.pop(0)
        if self.hook:
            self.hook()
        return FakeMarkingService({"Q22": _result()}).mark(req)


@pytest.fixture(autouse=True)
def no_waits(monkeypatch):
    monkeypatch.setattr(autoscore, "BUSY_WAIT_S", 0, raising=False)


@pytest.fixture
def use(client, settings):
    """Replace the app's queue with one using other settings; every worker is stopped afterwards."""
    queues, markers = [], []

    def make(marker=None, **changes):
        q = client.app.state.marking = MarkingQueue(client.app.state.sessions, replace(settings, **changes))
        queues.append(q)
        if marker:
            markers.append(marker)
        return q

    yield make
    for m in markers:
        m.release.set()
    for q in queues:
        q.close()


def booklet(client, H, enabled=True):
    e, b = ready_booklet(client, H)
    assert _toggle(client, H, e, enabled).status_code == 200
    with client.app.state.sessions() as s:     # the synthetic scans are images only and the reader is off here
        for page in s.scalars(select(DocumentPage)):
            page.text_source = "pdf_text"
        s.commit()
    return e, b["id"]


def draw(client, H, bid, q="Q22", page=2):
    r = region(client, H, bid, q, "A", page=page)
    assert r.status_code == 200, r.text
    return r.json()


def auto_ops(client):
    with client.app.state.sessions() as s:
        return s.scalars(select(Operation).where(Operation.kind == "ws_auto_mark")).all()


def page_source(client, page_no, source):
    with client.app.state.sessions() as s:
        s.scalar(select(DocumentPage).where(DocumentPage.page_no == page_no)).text_source = source
        s.commit()


def real(monkeypatch, marker):
    built = []

    def build(settings):
        built.append(settings.auto_marker)
        return marker

    monkeypatch.setattr(autoscore, "QuestionService", build)
    return built


def test_setting_is_validated_and_reported(client, H, monkeypatch, settings):
    monkeypatch.delenv("KARMA_AUTO_MARKER", raising=False)
    assert Settings().auto_marker == "fake"
    monkeypatch.setenv("KARMA_AUTO_MARKER", "Real ")
    with pytest.raises(ValueError, match="KARMA_AUTO_MARKER"):
        Settings()
    assert client.get("/api/health").json()["capabilities"]["auto_marker"] == "fake"
    assert client.get("/api/settings", headers=H["admin"]).json()["auto_marker"] == "fake"


def test_default_marker_never_builds_the_real_service(client, H, monkeypatch):
    built = real(monkeypatch, Marker())
    fake = Marker()
    monkeypatch.setattr(autoscore, "marking_service", fake)
    _, bid = booklet(client, H)
    w = draw(client, H, bid)
    assert fake.calls == ["Q22"] and built == []
    assert w["automation"]["marking"] == [] and w["marks"]


def test_thread_mode_returns_before_marking_then_shows_the_mark(client, H, monkeypatch, use):
    marker = Marker(hold=True)
    monkeypatch.setattr(autoscore, "marking_service", marker)
    _, bid = booklet(client, H)
    q = use(marker, job_mode="thread")
    w = draw(client, H, bid)
    assert w["automation"]["marking"] == ["Q22"] and w["marks"] == []
    assert marker.started.wait(10)
    assert ws(client, H, bid)["automation"]["marking"] == ["Q22"]
    q.submit(bid, "Q22", w["regions"][0]["id"], w["revisions"]["Q22"])   # the same region is not queued twice
    marker.release.set()
    q.close()
    w = ws(client, H, bid)
    assert w["automation"]["marking"] == [] and {m["examiner"] for m in w["marks"]} == {AUTO_MARK_ACTOR}
    assert marker.calls == ["Q22"]


def test_workspace_never_loses_a_result_that_lands_while_it_is_built(client, H, monkeypatch, use):
    """The route loads its state, the worker then finishes: the payload must not say 'idle' without the mark."""
    marker = Marker(hold=True)
    monkeypatch.setattr(autoscore, "marking_service", marker)
    _, bid = booklet(client, H)
    q = use(marker, job_mode="thread")
    draw(client, H, bid)
    waiting = q.waiting

    def finish_first(booklet_pk):
        marker.release.set()
        q.close()
        return waiting(booklet_pk)

    monkeypatch.setattr(q, "waiting", finish_first)
    w = ws(client, H, bid)
    assert w["automation"]["marking"] == [] and w["marks"]


def test_teacher_mark_during_inference_wins(client, H, monkeypatch, use):
    marker = Marker(hold=True)
    monkeypatch.setattr(autoscore, "marking_service", marker)
    _, bid = booklet(client, H)
    q = use(marker, job_mode="thread")
    draw(client, H, bid)
    assert marker.started.wait(10)
    assert step(client, H, bid, "Q22", "A", "S1", "no_award").status_code == 200
    marker.release.set()
    q.close()
    assert [m["examiner"] for m in ws(client, H, bid)["marks"]] == ["teacher"]
    assert auto_ops(client) == []


def test_off_mode_and_exam_switch_off_queue_nothing(client, H, monkeypatch, use):
    marker = Marker()
    monkeypatch.setattr(autoscore, "marking_service", marker)
    e, bid = booklet(client, H, enabled=False)
    q = use(job_mode="thread")
    assert draw(client, H, bid)["automation"]["marking"] == []
    q.close()
    assert _toggle(client, H, e, True).status_code == 200
    use(job_mode="off")
    w = draw(client, H, bid, "Q21", page=1)
    assert w["automation"]["marking"] == [] and marker.calls == [] and auto_ops(client) == []


def test_real_busy_twice_then_marks_with_a_fresh_service_each_time(client, H, monkeypatch, use):
    marker = Marker(reading.ReadingBusy("x"), reading.ReadingBusy("x"))
    built = real(monkeypatch, marker)
    _, bid = booklet(client, H)
    use(auto_marker="real")
    w = draw(client, H, bid)
    assert built == ["real"] * 3 and w["marks"] and w["referred"] == {}


@pytest.mark.parametrize("error, attempts, reason", [
    (reading.ReadingBusy("secret/path"), 3, "reader was busy"),
    (reading.ReadingUnavailable("secret/path"), 1, "reader is not available"),
    (reading.ReadingTimedOut("secret/path"), 1, "reader is not available"),
])
def test_reader_errors_refer_with_a_plain_reason(client, H, monkeypatch, use, error, attempts, reason):
    marker = Marker(*[error] * 3)
    built = real(monkeypatch, marker)
    _, bid = booklet(client, H)
    use(auto_marker="real")
    w = draw(client, H, bid)
    assert len(built) == attempts
    assert reason in w["referred"]["Q22"] and "secret" not in w["referred"]["Q22"] and w["marks"] == []


def test_page_without_text_blocks_real_mode_only_unless_confirmed_blank(client, H, monkeypatch, use):
    real(monkeypatch, Marker())
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    _, bid = booklet(client, H)
    page_source(client, 3, "none")                                  # page 3 is confirmed blank
    page_source(client, 4, "none")
    assert draw(client, H, bid)["marks"]                            # fake mode keeps today's rule
    use(auto_marker="real")
    assert "not been read" in draw(client, H, bid, "Q21", page=1)["referred"]["Q21"]


def test_confirmed_blank_page_does_not_block_real_mode(client, H, monkeypatch, use):
    real(monkeypatch, Marker())
    _, bid = booklet(client, H)
    page_source(client, 3, "none")
    use(auto_marker="real")
    assert draw(client, H, bid)["marks"]


def test_unread_rescan_of_a_confirmed_blank_page_blocks_real_mode(client, H, monkeypatch, use):
    real(monkeypatch, Marker())
    _, bid = booklet(client, H)
    rescan = client.post(f"/api/booklets/{bid}/pages/3/rescan", data={"reason": "writing was missed"},
                         files={"file": ("p.pdf", demo.booklet_pdf("BK0001", pages=1, seed=7))},
                         headers=H["scanner"])
    assert rescan.status_code == 200, rescan.text
    assert client.post(f"/api/booklets/{bid}/release", headers=H["scanner"]).status_code == 200
    use(auto_marker="real")
    w = draw(client, H, bid)
    assert w["marks"] == [] and "not been read" in w["referred"]["Q22"]


def test_page_read_during_evaluation_is_evaluated_again(client, H, monkeypatch, use):
    marker = Marker()
    real(monkeypatch, marker)
    review = autoscore._review_result

    def read_meanwhile(*args):
        out = review(*args)
        page_source(client, 4, "pdf_text")
        return out

    monkeypatch.setattr(autoscore, "_review_result", read_meanwhile)
    _, bid = booklet(client, H)
    page_source(client, 4, "none")
    use(auto_marker="real")
    w = draw(client, H, bid)
    assert w["referred"] == {} and w["marks"] and marker.calls == ["Q22"] and len(auto_ops(client)) == 1


def test_a_context_that_keeps_changing_is_left_to_the_teacher(client, H, monkeypatch):
    def change_subject():
        with client.app.state.sessions() as s:
            e = s.scalar(select(Exam))
            e.subject = "history" if e.subject == "english" else "english"
            s.commit()

    marker = Marker(hook=change_subject)
    monkeypatch.setattr(autoscore, "marking_service", marker)
    _, bid = booklet(client, H)
    w = draw(client, H, bid)
    assert marker.calls == ["Q22"] * 3
    assert w["marks"] == [] and w["referred"] == {} and auto_ops(client) == []


def test_a_failing_item_does_not_stop_the_worker(client, H, monkeypatch, use):
    marker = Marker()
    monkeypatch.setattr(autoscore, "marking_service", marker)
    mark, gate = autoscore.mark_confirmed_region, threading.Event()
    seen = []

    def first_fails(*args):
        seen.append(args[2])
        assert gate.wait(10)
        if len(seen) == 1:
            raise RuntimeError("synthetic failure")
        return mark(*args)

    monkeypatch.setattr(autoscore, "mark_confirmed_region", first_fails)
    _, bid = booklet(client, H)
    q = use(job_mode="thread")
    try:
        draw(client, H, bid)
        assert draw(client, H, bid, "Q21", page=1)["automation"]["marking"] == ["Q21", "Q22"]
    finally:
        gate.set()
    q.close()
    w = ws(client, H, bid)
    assert w["automation"]["marking"] == [] and list(w["referred"]) == ["Q21"] and len(seen) == 2


def test_restart_drops_the_queue_and_leaves_the_question_pending(client, H, monkeypatch, use, settings):
    marker = Marker(hold=True)
    monkeypatch.setattr(autoscore, "marking_service", marker)
    _, bid = booklet(client, H)
    use(marker, job_mode="thread")
    draw(client, H, bid)
    assert marker.started.wait(10)
    second = TestClient(create_app(settings))
    w = ws(second, {"teacher": h(second, "teacher")}, bid)
    assert w["automation"]["marking"] == [] and w["result"]["questions"]["Q22"]["state"] == "pending"
    assert marker.calls == ["Q22"]


def test_reads_replay_without_calling_any_marker(client, H, monkeypatch):
    monkeypatch.setattr(autoscore, "marking_service", FakeMarkingService({"Q22": _result()}))
    _, bid = booklet(client, H)
    draw(client, H, bid, "Q21", page=1)
    draw(client, H, bid)
    with client.app.state.sessions() as s:                          # finish Q21 so the booklet can be signed off
        assert s.scalar(select(Operation).where(Operation.kind == "ws_auto_mark")) is not None
    w = ws(client, H, bid)
    assert client.post(f"/api/booklets/{bid}/questions/Q21/resolve", headers=H["teacher"], json={
        "op_id": "resolve-synthetic", "expected_revision": w["revisions"]["Q21"], "note": "Checked"}).status_code == 200
    for s in ("A1", "A2", "A3"):
        assert step(client, H, bid, "Q21", "A", s, "award").status_code == 200

    def forbidden(*args):
        raise AssertionError("replay must not call a marker")

    monkeypatch.setattr(autoscore.marking_service, "mark", forbidden)
    monkeypatch.setattr(autoscore, "QuestionService", forbidden)
    assert ws(client, H, bid)["marks"]
    assert signoff(client, H, bid).status_code == 200
    assert client.get(f"/api/booklets/{bid}/report", headers=H["teacher"]).status_code == 200
    assert client.get("/api/audit", headers=H["admin"]).json()["verified"] is True


def hold_items(monkeypatch):
    """Keep queued answers waiting until the returned event is set."""
    mark, gate = autoscore.mark_confirmed_region, threading.Event()

    def held(*args):
        assert gate.wait(10)
        return mark(*args)

    monkeypatch.setattr(autoscore, "mark_confirmed_region", held)
    return gate


def flag_and_resolve(client, H, bid):
    for action, body in (("refer", {"reason": "Look again"}), ("resolve", {"note": "Checked"})):
        r = client.post(f"/api/booklets/{bid}/questions/Q22/{action}", headers=H["teacher"], json={
            "op_id": f"{action}-synthetic", "expected_revision": ws(client, H, bid)["revisions"]["Q22"], **body})
        assert r.status_code == 200, r.text


@pytest.mark.parametrize("when", ["waiting", "reading"])
def test_a_flag_resolved_meanwhile_drops_the_queued_answer(client, H, monkeypatch, use, when):
    marker = Marker(hold=when == "reading")
    monkeypatch.setattr(autoscore, "marking_service", marker)
    gate = hold_items(monkeypatch)
    if when == "reading":
        gate.set()
    _, bid = booklet(client, H)
    q = use(marker, job_mode="thread")
    try:
        draw(client, H, bid)
        assert when == "waiting" or marker.started.wait(10)
        flag_and_resolve(client, H, bid)
    finally:
        gate.set()
        marker.release.set()
    q.close()
    assert auto_ops(client) == [] and ws(client, H, bid)["marks"] == []
    assert marker.calls == ([] if when == "waiting" else ["Q22"])


def test_two_regions_drawn_quickly_refer_the_question(client, H, monkeypatch, use):
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    gate = hold_items(monkeypatch)
    _, bid = booklet(client, H)
    q = use(job_mode="thread")
    try:
        draw(client, H, bid)
        draw(client, H, bid)
    finally:
        gate.set()
    q.close()
    assert "multiple" in ws(client, H, bid)["referred"]["Q22"] and len(auto_ops(client)) == 1


def test_a_region_of_another_or_missing_booklet_is_not_marked(client, H, monkeypatch, settings):
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    e, b = ready_booklet(client, H)
    rid = draw(client, H, b["id"])["regions"][0]["id"]              # auto-mark still off
    other = upload_booklet(client, H, e["id"], "BK0002")["id"]
    client.post(f"/api/booklets/{other}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{other}/release", headers=H["scanner"]).status_code == 200
    assert client.post(f"/api/booklets/{other}/start-marking", headers=H["teacher"]).status_code == 200
    assert _toggle(client, H, e, True).status_code == 200
    with client.app.state.sessions() as s:
        autoscore.mark_confirmed_region(s, s.get(Booklet, other), rid, 0, settings)
        autoscore.mark_confirmed_region(s, None, rid, 0, settings)
    assert auto_ops(client) == []


# A box is drawn on the image the screen shows. If the page is turned afterwards, the box no longer fits it.

def shown(client, H, bid, page_no=2):
    pages = client.get(f"/api/booklets/{bid}", headers=H["teacher"]).json()["pages"]
    return next(p["view_sha"] for p in pages if p["page_no"] == page_no and p["current"])


def turn(client, settings, degrees=180, page_no=2):
    with client.app.state.sessions() as s:
        row = s.scalar(select(DocumentPage).where(DocumentPage.page_no == page_no))
        processing.rotate_view(s, settings, row, degrees, "synthetic")
        s.commit()


def unprocess(client, page_no=2):
    """Take the page back to "not processed yet". Returns the step that processes it, turning it by `degrees`."""
    with client.app.state.sessions() as s:
        row = s.scalar(select(DocumentPage).where(DocumentPage.page_no == page_no))
        saved = {c.key: getattr(row, c.key) for c in DocumentPage.__table__.columns}
        s.delete(row)
        s.commit()

    def process(settings, degrees=0):
        with client.app.state.sessions() as s:
            s.add(DocumentPage(**saved))
            s.commit()
        if degrees:
            turn(client, settings, degrees, page_no)

    return process


def assert_referred_as_turned(client, H, bid):
    w = ws(client, H, bid)
    assert w["marks"] == [] and "page was turned" in w["referred"]["Q22"]
    [op] = auto_ops(client)
    assert op.args["route"] == "teacher" and op.args["result"] is None and op.args["decisions"] == []


@pytest.mark.parametrize("degrees", [180, 0])
def test_a_page_processed_while_the_answer_waits(client, H, monkeypatch, use, settings, degrees):
    marker = Marker()
    monkeypatch.setattr(autoscore, "marking_service", marker)
    gate = hold_items(monkeypatch)
    _, bid = booklet(client, H)
    process = unprocess(client)
    q = use(job_mode="thread")
    try:
        draw(client, H, bid)
        process(settings, degrees)
    finally:
        gate.set()
    q.close()
    if degrees:
        assert marker.calls == []
        assert_referred_as_turned(client, H, bid)
    else:                                                           # same image as drawn on: marked normally
        assert marker.calls == ["Q22"] and ws(client, H, bid)["marks"]


def test_a_page_still_unread_keeps_that_reason(client, H, monkeypatch):
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    _, bid = booklet(client, H)
    unprocess(client)
    assert "not been read" in draw(client, H, bid)["referred"]["Q22"]


def test_a_page_turned_during_inference_is_referred_not_marked_again(client, H, monkeypatch, settings):
    marker = Marker(hook=lambda: len(marker.calls) == 1 and turn(client, settings))   # turned once
    monkeypatch.setattr(autoscore, "marking_service", marker)
    _, bid = booklet(client, H)
    draw(client, H, bid)
    assert marker.calls == ["Q22"]
    assert_referred_as_turned(client, H, bid)


def written(client):
    with client.app.state.sessions() as s:
        return [s.scalar(select(func.count()).select_from(t)) for t in (Operation, Region, AuditRow)]


def test_a_box_drawn_on_an_outdated_screen_writes_nothing(client, H, monkeypatch, settings):
    marker = Marker()
    monkeypatch.setattr(autoscore, "marking_service", marker)
    _, bid = booklet(client, H)
    seen = shown(client, H, bid)
    turn(client, settings)
    body = {"op_id": "stale-screen-1", "expected_revision": ws(client, H, bid)["revisions"]["Q22"], "page_no": 2,
            "revision": 1, "x": 0.05, "y": 0.05, "w": 0.9, "h": 0.4, "question_id": "Q22", "option_id": "A"}

    def post(**changes):
        return client.post(f"/api/booklets/{bid}/regions", json={**body, **changes}, headers=H["teacher"])

    before = written(client)
    r = post(view_sha=seen)
    assert r.status_code == 409 and "page was turned since your screen loaded" in r.json()["detail"]
    assert written(client) == before and marker.calls == [] and ws(client, H, bid)["automation"]["marking"] == []
    assert post(view_sha="not-a-sha").status_code == 422
    assert post(view_sha=shown(client, H, bid)).status_code == 200 and marker.calls == ["Q22"]
    after = written(client)
    assert post(view_sha=seen).status_code == 200 and written(client) == after      # a used op_id: as before


def test_process_mode_marks_a_region_while_the_document_worker_reads(client, H, monkeypatch, use, settings):
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    e, bid = booklet(client, H)
    with TestClient(create_app(replace(settings, job_mode="off"))) as off:
        other = upload_booklet(off, H, e["id"], "BK0002")["document"]["doc_id"]     # its job waits for the worker
    monkeypatch.setattr(jobs, "_work", held_work)
    hold = settings.app_dir / "hold"
    hold.touch()
    app = create_app(replace(settings, job_mode="process"))
    with TestClient(app) as server:
        try:
            wait_for((settings.app_dir / "entered").exists)
            draw(server, H, bid)
            wait_for(lambda: ws(server, H, bid)["marks"], 10)
            assert {m["examiner"] for m in ws(server, H, bid)["marks"]} == {AUTO_MARK_ACTOR}
            with app.state.sessions() as s:
                assert s.scalar(select(Document).where(Document.doc_id == other)).status == "processing"
        finally:
            hold.unlink()
            app.state.marking.close()


def test_another_process_cannot_change_the_answer_between_recheck_and_commit(client, H, monkeypatch, settings):
    """The document worker is another process: WRITE_LOCK does not stop it, the database write lock must."""
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    _, bid = booklet(client, H)
    execute, blocked = autoscore.execute, []

    def write_first(*args, **kwargs):
        conn = sqlite3.connect(settings.app_dir / "karma.db", timeout=0.1)
        try:
            with conn:
                conn.execute("UPDATE document_pages SET text_source = 'none' WHERE page_no = 4")
        except sqlite3.OperationalError as exc:
            blocked.append(str(exc))
        finally:
            conn.close()
        return execute(*args, **kwargs)

    monkeypatch.setattr(autoscore, "execute", write_first)
    assert draw(client, H, bid)["marks"]
    assert blocked == ["database is locked"]


def test_a_recheck_that_drops_the_answer_releases_the_database(client, H, monkeypatch, settings):
    e, b = ready_booklet(client, H)
    rid = draw(client, H, b["id"])["regions"][0]["id"]              # auto-mark still off
    assert _toggle(client, H, e, True).status_code == 200
    review = autoscore._review_result

    def switched_off_meanwhile(*args):
        out = review(*args)
        with client.app.state.sessions() as s:
            s.scalar(select(Exam)).auto_mark = False
            s.commit()
        return out

    monkeypatch.setattr(autoscore, "_review_result", switched_off_meanwhile)
    with client.app.state.sessions() as s:
        booklet_row = s.get(Booklet, b["id"])
        revision = ws(client, H, b["id"])["revisions"]["Q22"]
        autoscore.mark_confirmed_region(s, booklet_row, rid, revision, settings)
        conn = sqlite3.connect(settings.app_dir / "karma.db", timeout=0, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")                         # while the marking session is still open
            conn.execute("ROLLBACK")
        finally:
            conn.close()
    assert auto_ops(client) == []


def held(settings):
    """Whether some connection holds the database write lock."""
    try:
        write_probe(settings)
    except sqlite3.OperationalError:
        return True
    return False


def create(client, s, bid, **changes):
    """Call create_region the way a route does, keeping its session `s` open."""
    s.info["marking"] = client.app.state.marking
    st = load(s, s.get(Booklet, bid))
    args = dict(page_no=2, revision=1, box=(0.05, 0.05, 0.9, 0.4), qid="Q22", oid="A", op_id="region-check-1",
                expected_revision=st.ws.revision("Q22"), action="region_drawn") | changes
    return workspace_ops.create_region(s, st, SimpleNamespace(username="teacher"), **args)


def test_the_region_check_and_write_share_one_database_transaction(client, H, monkeypatch, settings):
    marker = Marker(hook=lambda: write_probe(settings))             # never held while the marker runs
    monkeypatch.setattr(autoscore, "marking_service", marker)
    _, bid = booklet(client, H)
    drawn_on = shown(client, H, bid)
    check, after_attempt, seen = processing.shown_sha, workspace_ops.invalidate_auto_marks, []

    def checked(*args):
        seen.append(("check", held(settings)))
        return check(*args)

    def attempt_written(*args, **kwargs):
        seen.append(("attempt written", held(settings)))           # no other process got in since the check
        return after_attempt(*args, **kwargs)

    monkeypatch.setattr(processing, "shown_sha", checked)
    monkeypatch.setattr(workspace_ops, "invalidate_auto_marks", attempt_written)
    with client.app.state.sessions() as s:
        create(client, s, bid, view_sha=drawn_on)
        assert not held(settings)
    assert [entry for entry in seen if entry[0] == "attempt written"] == [("attempt written", True)]
    assert next(locked for name, locked in seen if name == "check") is True
    assert marker.calls == ["Q22"] and ws(client, H, bid)["marks"]


@pytest.mark.parametrize("changes", [
    {"revision": 9},                                                # 422: not the current page revision
    {"view_sha": "0" * 64},                                         # 409: the page was turned
    {"suggestion_id": 999},                                         # 409: suggestion no longer open
    {"op_id": "used-op-1", "box": (0.1, 0.1, 0.5, 0.2)},            # 409: op_id already used
    {"qid": "Q99", "expected_revision": 0},                         # refused by the scheme
    {"expected_revision": 99},                                      # refused by the workspace command
])
def test_a_refused_region_releases_the_database(client, H, monkeypatch, settings, changes):
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    _, bid = booklet(client, H, enabled=False)
    with client.app.state.sessions() as s:
        create(client, s, bid, op_id="used-op-1")
    before, at_check = written(client), []
    loaded = workspace_ops.load

    def checked(*args):
        at_check.append(held(settings))
        return loaded(*args)

    monkeypatch.setattr(workspace_ops, "load", checked)
    with client.app.state.sessions() as s:
        with pytest.raises(Exception) as refusal:
            create(client, s, bid, **changes)
        assert not held(settings)                                   # while the request's session is still open
    assert at_check[0] is True, refusal.value
    assert written(client) == before                                # no operation, region or audit row


def test_a_failed_invalidation_stores_no_part_of_the_region(client, H, monkeypatch):
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    _, bid = booklet(client, H)
    assert draw(client, H, bid)["marks"]                            # the next region must invalidate this mark
    before = written(client)

    def refused(*_):
        raise Conflict("synthetic refusal")

    with monkeypatch.context() as m, client.app.state.sessions() as s:
        m.setattr(Workspace, "invalidate_auto_marks", refused)
        with pytest.raises(Conflict, match="synthetic"):
            create(client, s, bid)
    assert written(client) == before
    with client.app.state.sessions() as s:
        create(client, s, bid)                                      # the same op_id is still unused
    assert written(client)[:2] == [before[0] + 2, before[1] + 1]


def test_attempt_invalidation_and_region_are_stored_in_one_commit(client, H, monkeypatch):
    monkeypatch.setattr(autoscore, "marking_service", Marker())
    _, bid = booklet(client, H)
    assert draw(client, H, bid)["marks"]
    before, commits = written(client), []
    with client.app.state.sessions() as s:
        event.listen(s, "after_commit", lambda _: commits.append(written(client)))
        create(client, s, bid)
    [after] = commits                                               # one commit holds all of it
    assert after == written(client) and after[:2] == [before[0] + 2, before[1] + 1]
    with client.app.state.sessions() as s:
        kinds = [o.kind for o in s.scalars(select(Operation).order_by(Operation.id))]
    assert kinds[-2:] == ["ws_attempt", "ws_auto_invalidate"]
    assert client.get("/api/audit", headers=H["admin"]).json()["verified"] is True


def test_the_document_worker_turns_the_page_while_the_answer_waits(client, H, monkeypatch, use, settings):
    marker = Marker()
    monkeypatch.setattr(autoscore, "marking_service", marker)
    gate = hold_items(monkeypatch)
    _, bid = booklet(client, H)
    unprocess(client)
    q = use(job_mode="thread")
    try:
        drawn_on = shown(client, H, bid)                            # the scan: page 2 is not processed yet
        assert draw(client, H, bid)["automation"]["marking"] == ["Q22"]
        with client.app.state.sessions() as s:
            d = s.scalar(select(Document).where(Document.booklet_pk == bid))
            jobs.enqueue(s, d)
            s.commit()

        def finished():
            with client.app.state.sessions() as s:
                return s.get(DocumentJob, d.id) is None

        monkeypatch.setattr(jobs, "_work", held_work)               # no `hold` file: it only reads, turning pages
        with TestClient(create_app(replace(settings, job_mode="process", maths_model=""))):
            wait_for(finished)
        assert shown(client, H, bid) != drawn_on
    finally:
        gate.set()
    q.close()
    assert marker.calls == []
    assert_referred_as_turned(client, H, bid)
