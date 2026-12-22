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
from tests.test_web_api import H, client, ready_booklet, region, settings, signoff, step, ws  # noqa: F401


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
    assert region(client, H, bid, "Q21", "A").json()["marks"] == []
    assert calls == []
    assert _toggle(client, H, e, True).json()["auto_mark"] is True
    response = region(client, H, bid, "Q22", "A", page=2)
    assert response.status_code == 200, response.text
    w = response.json()
    assert w["referred"] == {}, w["referred"]
    assert {m["examiner"] for m in w["marks"]} == {AUTO_MARK_ACTOR}
    assert w["result"]["questions"]["Q22"]["marks"] == "2"
    assert calls == ["Q22"]
    with client.app.state.sessions() as s:
        args = s.scalar(select(Operation).where(Operation.kind == "ws_auto_mark")).args
        assert args["result"]["marks"] == "2"
        assert args["result"]["steps"][0]["awarded"] == "1"
        assert args["result"]["threshold"] == .95
        assert args["result"]["model_version"] == "scripted-test"
        assert "timings_ms" not in args["result"] and "answer_image" not in args
    assert _toggle(client, H, e, False).json()["auto_mark"] is False
    assert ws(client, H, bid)["marks"] == w["marks"]
    assert signoff(client, H, bid).status_code == 409
    overridden = step(client, H, bid, "Q22", "A", "S2", "no_award").json()
    assert next(m for m in overridden["marks"] if m["step_id"] == "S2")["examiner"] == "teacher"
    rescan = client.post(f"/api/booklets/{bid}/pages/2/rescan", data={"reason": "fresh scan"},
                         files={"file": ("p1.pdf", demo.booklet_pdf("BK0001", pages=1, seed=7))},
                         headers=H["scanner"])
    assert rescan.status_code == 200, rescan.text
    assert ws(client, H, bid)["marks"] == []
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
