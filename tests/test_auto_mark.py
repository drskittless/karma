"""Synthetic HTTP workflow coverage for the opt-in marking service."""
import io
from dataclasses import replace
from fractions import Fraction

import pytest
from PIL import Image
from sqlalchemy import select

from karma.contracts.fake import FakeMarkingService
from karma.contracts.marking import MarkResult, StepAward
from karma.marking.workspace import AUTO_MARK_ACTOR
from karma_web import autoscore, demo
from karma_web.db import DocumentPage, Operation, RegionSuggestion
from karma_web.state import WRITE_LOCK
from tests.test_web_api import (H, client, ready_booklet, region, settings, setup_exam, signoff, step,  # noqa: F401
                                upload_booklet, ws)


def _result():
    return MarkResult("Q22", "auto", Fraction(2), Fraction(2), .99,
                      tuple(StepAward(s, Fraction(1), "Visible work", .99) for s in ("S1", "S2")),
                      "Both steps evidenced", "fake", "scripted-test", .95, {"total": 100})


def _toggle(client, H, e, enabled, user="admin"):
    return client.put(f"/api/exams/{e['id']}", json={"auto_mark": enabled}, headers=H[user])


def test_opt_in_auto_mark_replay_override_and_rescan(client, H, monkeypatch):
    e, b = ready_booklet(client, H)
    bid = b["id"]
    assert e["auto_mark"] is False
    assert _toggle(client, H, e, True, "teacher").status_code == 403
    assert _toggle(client, H, e, True, "scanner").status_code == 403
    calls = []
    fake = FakeMarkingService({"Q22": _result()})

    def mark(req):
        assert not WRITE_LOCK._is_owned()
        assert req.answer_text is None
        with Image.open(io.BytesIO(req.answer_image)) as img:
            assert img.format == "PNG" and min(img.size) > 0
        calls.append(req.question_id)
        return fake.mark(req)

    monkeypatch.setattr(autoscore.marking_service, "mark", mark)
    monkeypatch.setattr(autoscore, "perf_counter_ns", iter((5_000_000, 8_000_000)).__next__)
    inactive = region(client, H, bid, "Q21", "A").json()
    assert inactive["marks"] == []
    assert inactive["automation"] == {"questions": {}, "service_ms": None, "timed_runs": 0, "marking": []}
    assert calls == []
    assert _toggle(client, H, e, True).json()["auto_mark"] is True
    response = region(client, H, bid, "Q22", "A", page=2)
    assert response.status_code == 200, response.text
    w = response.json()
    assert w["referred"] == {}, w["referred"]
    assert {m["examiner"] for m in w["marks"]} == {AUTO_MARK_ACTOR}
    assert w["result"]["questions"]["Q22"]["marks"] == "2"
    assert w["automation"] == {
        "questions": {"Q22": {"reason": "Both steps evidenced", "steps": [
            {"step_id": "S1", "awarded": "1", "evidence": "Visible work"},
            {"step_id": "S2", "awarded": "1", "evidence": "Visible work"},
        ]}},
        "service_ms": 3, "timed_runs": 1, "marking": [],
    }
    assert client.get(f"/api/booklets/{bid}/workspace", headers=H["scanner"]).status_code == 403
    assert calls == ["Q22"]
    with client.app.state.sessions() as s:
        args = s.scalar(select(Operation).where(Operation.kind == "ws_auto_mark")).args
        assert args["result"]["marks"] == "2"
        assert args["result"]["steps"][0]["awarded"] == "1"
        assert args["result"]["threshold"] == .95
        assert args["result"]["model_version"] == "scripted-test"
        assert "timings_ms" not in args["result"] and "answer_image" not in args
        assert "service_ms" not in args
    assert _toggle(client, H, e, False).json()["auto_mark"] is False
    replay = ws(client, H, bid)
    assert replay["marks"] == w["marks"]
    assert replay["automation"] == w["automation"]
    assert signoff(client, H, bid).status_code == 409
    overridden = step(client, H, bid, "Q22", "A", "S2", "no_award").json()
    assert next(m for m in overridden["marks"] if m["step_id"] == "S2")["examiner"] == "teacher"
    assert [s["step_id"] for s in overridden["automation"]["questions"]["Q22"]["steps"]] == ["S1"]
    rescan = client.post(f"/api/booklets/{bid}/pages/2/rescan", data={"reason": "fresh scan"},
                         files={"file": ("p1.pdf", demo.booklet_pdf("BK0001", pages=1, seed=7))},
                         headers=H["scanner"])
    assert rescan.status_code == 200, rescan.text
    rescanned = ws(client, H, bid)
    assert rescanned["marks"] == []
    assert rescanned["automation"] == {"questions": {}, "service_ms": 3, "timed_runs": 1, "marking": []}
    assert calls == ["Q22"]


def test_accepting_suggestion_uses_oriented_view_and_removal_refers(client, H, monkeypatch):
    e, b = ready_booklet(client, H)
    bid = b["id"]
    assert _toggle(client, H, e, True).status_code == 200
    rotate = client.post(f"/api/booklets/{bid}/pages/2/rotate", json={"degrees": 90, "revision": 1},
                         headers=H["scanner"])
    assert rotate.status_code == 200, rotate.text
    page = client.get(f"/api/documents/{b['document']['doc_id']}", headers=H["teacher"]).json()["page_details"][1]
    assert page["view_sha"] != page["image_sha"]
    with client.app.state.sessions() as s:
        g = RegionSuggestion(booklet_id=bid, page_no=2, revision=1, question_id="Q22",
                             x=.05, y=.05, w=.9, h=.4, evidence="Synthetic")
        s.add(g)
        s.commit()
        sid = g.id
    monkeypatch.setattr(autoscore, "marking_service", FakeMarkingService({"Q22": _result()}))
    answer = client.post(f"/api/suggestions/{sid}/accept", headers=H["teacher"],
                         json={"op_id": "accept-synthetic", "expected_revision": 0, "option_id": "A"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["marks"], answer.json()["referred"]
    with client.app.state.sessions() as s:
        assert s.scalar(select(Operation).where(Operation.kind == "ws_auto_mark")).args["view_sha"] == page["view_sha"]
        assert s.get(RegionSuggestion, sid).status == "accepted"
    rid = answer.json()["regions"][0]["id"]
    removed = client.post(f"/api/regions/{rid}/remove", headers=H["teacher"], json={"reason": "Incorrect region"})
    assert removed.status_code == 200, removed.text
    assert removed.json()["marks"] == []
    assert removed.json()["referred"]["Q22"]
    assert region(client, H, bid, "Q21", "A").json()["referred"]["Q21"] == "OR question requires teacher review"


def test_unread_page_refers_because_the_answer_may_continue_there(client, H, monkeypatch):
    e, b = ready_booklet(client, H)
    assert _toggle(client, H, e, True).status_code == 200
    with client.app.state.sessions() as s:                         # page 3 timed out or is still being read
        s.delete(s.scalar(select(DocumentPage).where(DocumentPage.page_no == 3)))
        s.commit()
    fake = FakeMarkingService({"Q22": _result()})
    monkeypatch.setattr(autoscore, "marking_service", fake)
    w = region(client, H, b["id"], "Q22", "A", page=2).json()
    assert w["marks"] == [] and "not been read" in w["referred"]["Q22"]


@pytest.mark.parametrize("kind", ["teacher", "partial", "error", "additional-region", "teacher-edit"])
def test_auto_mark_defers_or_checks_for_concurrent_edits(client, H, monkeypatch, kind):
    e, b = ready_booklet(client, H)
    bid = b["id"]
    assert _toggle(client, H, e, True).status_code == 200
    scripted = _result()

    def mark(req):
        assert not WRITE_LOCK._is_owned()
        if kind == "error":
            raise RuntimeError("unavailable")
        if kind == "teacher-edit":
            assert step(client, H, bid, "Q22", "A", "S1", "no_award").status_code == 200
        if kind == "teacher":
            return FakeMarkingService().mark(req)
        if kind == "partial":
            return replace(scripted, marks=Fraction(3, 2),
                           steps=(replace(scripted.steps[0], awarded=Fraction(1, 2)), *scripted.steps[1:]))
        return scripted

    monkeypatch.setattr(autoscore.marking_service, "mark", mark)
    first = region(client, H, bid, "Q22", "A", page=2)
    assert first.status_code == 200, first.text
    if kind == "teacher-edit":
        assert [m["examiner"] for m in first.json()["marks"]] == ["teacher"]
        assert first.json()["referred"] == {}
    else:
        if kind == "additional-region":
            assert first.json()["marks"]
        w = region(client, H, bid, "Q22", "A", page=2).json() if kind == "additional-region" else first.json()
        assert w["marks"] == []
        assert w["referred"]["Q22"]
        assert w["result"]["questions"]["Q22"]["state"] == "referred"


def _record_calls(monkeypatch, result):
    calls = []
    fake = FakeMarkingService({"Q22": result})

    def mark(req):
        calls.append(req.question_id)
        return fake.mark(req)

    monkeypatch.setattr(autoscore.marking_service, "mark", mark)
    return calls


def _auto_operations(client):
    with client.app.state.sessions() as s:
        return [o.args for o in s.scalars(select(Operation).where(Operation.kind == "ws_auto_mark")
                                          .order_by(Operation.id))]


def _referred(w, args):
    return (w["marks"], bool(w["referred"].get("Q22")), args["route"], args["decisions"]) == ([], True, "teacher", [])


def _blank_evidence(r):
    return replace(r, steps=(r.steps[0], replace(r.steps[1], evidence=" ")))


UNSUPPORTED = {
    "below threshold": lambda r: replace(r, confidence=.94),
    "at threshold": lambda r: replace(r, confidence=r.threshold),
    "no threshold": lambda r: replace(r, threshold=None),
    "zero threshold": lambda r: replace(r, threshold=0.0),
    "blank evidence": _blank_evidence,
    "blank model": lambda r: replace(r, model=" "),
    "blank model version": lambda r: replace(r, model_version=""),
    "blank reason": lambda r: replace(r, reason=" "),
}


def test_only_a_supported_result_above_its_threshold_is_accepted(client, H, monkeypatch):
    e, _ = setup_exam(client, H)                    # one exam, one booklet per case: the fixtures are slow
    assert _toggle(client, H, e, True).status_code == 200
    cases = {**UNSUPPORTED, "just above threshold": lambda r: replace(r, confidence=.9501)}
    wrong = []
    for number, (name, change) in enumerate(cases.items(), 1):
        bid = upload_booklet(client, H, e["id"], f"BK{number:04}")["id"]
        assert client.post(f"/api/booklets/{bid}/pages/3/blank", headers=H["scanner"]).status_code == 200
        assert client.post(f"/api/booklets/{bid}/release", headers=H["scanner"]).status_code == 200
        assert client.post(f"/api/booklets/{bid}/start-marking", headers=H["teacher"]).status_code == 200
        monkeypatch.setattr(autoscore, "marking_service", FakeMarkingService({"Q22": change(_result())}))
        response = region(client, H, bid, "Q22", "A", page=2)
        assert response.status_code == 200, response.text
        w, args = response.json(), _auto_operations(client)[-1]
        if name in UNSUPPORTED:
            ok = _referred(w, args)
        else:
            ok = w["referred"] == {} and len(w["marks"]) == 2 and args["route"] == "auto"
        if not ok:
            wrong.append(name)
    assert wrong == []


@pytest.mark.parametrize("carry_forward", [False, True])
def test_award_without_its_prerequisite(client, H, monkeypatch, carry_forward):
    doc = demo.scheme_doc()
    s2 = next(q for q in doc["questions"] if q["id"] == "Q22")["options"][0]["steps"][1]
    assert s2["prerequisites"] == ["S1"]
    s2["carry_forward"] = carry_forward
    monkeypatch.setattr(demo, "scheme_doc", lambda: doc)
    e, b = ready_booklet(client, H)
    assert _toggle(client, H, e, True).status_code == 200
    r = _result()
    r = replace(r, marks=Fraction(1), steps=(replace(r.steps[0], awarded=Fraction(0)), r.steps[1]))
    monkeypatch.setattr(autoscore, "marking_service", FakeMarkingService({"Q22": r}))
    w = region(client, H, b["id"], "Q22", "A", page=2).json()
    args, = _auto_operations(client)
    if carry_forward:
        assert w["referred"] == {}
        assert args["decisions"] == [["S1", "no_award"], ["S2", "award"]]
    else:
        assert _referred(w, args)


def test_question_the_teacher_started_marking_is_left_alone(client, H, monkeypatch):
    e, b = ready_booklet(client, H)
    bid = b["id"]
    calls = _record_calls(monkeypatch, _result())
    rid = region(client, H, bid, "Q22", "A", page=2).json()["regions"][0]["id"]
    assert step(client, H, bid, "Q22", "A", "S1", "no_award").status_code == 200
    # Only the new region stays active, so the answer is not ambiguous.
    removed = client.post(f"/api/regions/{rid}/remove", headers=H["teacher"], json={"reason": "Redraw"})
    assert removed.status_code == 200, removed.text
    before = removed.json()["marks"]
    assert [m["examiner"] for m in before] == ["teacher"]
    assert _toggle(client, H, e, True).status_code == 200
    response = region(client, H, bid, "Q22", "A", page=2)
    assert response.status_code == 200, response.text
    w = response.json()
    assert calls == [] and _auto_operations(client) == []
    assert w["marks"] == before and w["referred"] == {}


@pytest.mark.parametrize("change", ["rescan", "withdraw"])
def test_auto_mark_waits_for_a_complete_released_booklet(client, H, monkeypatch, change):
    e, b = ready_booklet(client, H)
    bid = b["id"]
    assert _toggle(client, H, e, True).status_code == 200
    calls = _record_calls(monkeypatch, _result())
    # Before release marking has not started, so no region can be drawn at all.
    unreleased = upload_booklet(client, H, e["id"], "BK0002")["id"]
    early = client.post(f"/api/booklets/{unreleased}/regions", headers=H["teacher"], json={
        "op_id": "early-region", "expected_revision": 0, "page_no": 2, "revision": 1,
        "x": .05, "y": .05, "w": .9, "h": .4, "question_id": "Q22", "option_id": "A"})
    assert early.status_code == 409, early.text
    # Marking stays open after both changes to page 1; the answer is on page 2. A rescan takes the release back. A
    # withdrawn page leaves the booklet released but incomplete.
    if change == "rescan":
        r = client.post(f"/api/booklets/{bid}/pages/1/rescan", data={"reason": "fresh scan"},
                        files={"file": ("p1.pdf", demo.booklet_pdf("BK0001", pages=1, seed=7))}, headers=H["scanner"])
    else:
        r = client.post(f"/api/booklets/{bid}/pages/1/withdraw", json={"revision": 1, "reason": "wrong booklet"},
                        headers=H["scanner"])
    assert r.status_code == 200, r.text
    assert r.json()["released"] is (change == "withdraw")
    response = region(client, H, bid, "Q22", "A", page=2)
    assert response.status_code == 200, response.text
    w = response.json()
    assert calls == [] and _auto_operations(client) == []
    assert w["marks"] == [] and w["referred"] == {}


def test_referred_question_keeps_evidence_for_active_ai_steps(client, H, monkeypatch):
    e, b = ready_booklet(client, H)
    bid = b["id"]
    assert _toggle(client, H, e, True).status_code == 200
    monkeypatch.setattr(autoscore, "marking_service", FakeMarkingService({"Q22": _result()}))
    marked = region(client, H, bid, "Q22", "A", page=2).json()
    referred = client.post(f"/api/booklets/{bid}/questions/Q22/refer", headers=H["teacher"], json={
        "op_id": "refer-synthetic", "expected_revision": marked["revisions"]["Q22"], "reason": "Check again"})
    assert referred.status_code == 200, referred.text
    w = ws(client, H, bid)
    assert w["result"]["questions"]["Q22"]["option_id"] is None
    assert w["automation"]["questions"] == marked["automation"]["questions"]
    overridden = step(client, H, bid, "Q22", "A", "S2", "no_award")
    assert overridden.status_code == 200, overridden.text
    assert [s["step_id"] for s in overridden.json()["automation"]["questions"]["Q22"]["steps"]] == ["S1"]
