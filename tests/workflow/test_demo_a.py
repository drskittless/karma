"""Demo A acceptance through the real API with a synthetic booklet and scripted marks."""
from dataclasses import replace
from unittest.mock import Mock

from sqlalchemy import select

from karma.contracts.fake import FakeMarkingService
from karma.marking.workspace import AUTO_MARK_ACTOR
from karma_web import autoscore, demo
from karma_web.db import Operation
from tests.test_auto_mark import _result, _toggle
from tests.test_web_api import H, client, op, ready_booklet, region, settings, signoff, step  # noqa: F401


def test_demo_a_auto_mark_to_published_result(client, H, monkeypatch):
    # Give Q21 one option so its referral comes from the service.
    scheme = demo.scheme_doc()
    q21 = next(q for q in scheme["questions"] if q["id"] == "Q21")
    q21.update(choice_rule="single", options=q21["options"][:1], title="AP: sum of last ten terms")
    monkeypatch.setattr(demo, "scheme_doc", lambda: scheme)
    automatic = _result()
    reason = "Synthetic referral: the answer is unreadable"
    referral = replace(automatic, question_id="Q21", route="teacher", marks=None, steps=(),
                       confidence=0.2, reason=reason)
    fake = FakeMarkingService({"Q21": referral, "Q22": automatic})
    mark = Mock(wraps=fake.mark)
    monkeypatch.setattr(fake, "mark", mark)
    monkeypatch.setattr(autoscore, "marking_service", fake)

    exam, booklet = ready_booklet(client, H)
    bid = booklet["id"]
    publish_url = f"/api/booklets/{bid}/publish"
    assert exam["auto_mark"] is False
    disabled = region(client, H, bid, "Q22", "A", page=2)
    assert disabled.status_code == 200, disabled.text
    workspace = disabled.json()
    assert workspace["marks"] == [] and workspace["referred"] == {}
    mark.assert_not_called()
    rid = workspace["regions"][0]["id"]
    removed = client.post(f"/api/regions/{rid}/remove", headers=H["teacher"],
                          json={"reason": "Redraw the test region after enabling auto-mark"})
    assert removed.status_code == 200, removed.text

    enabled = _toggle(client, H, exam, True)
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["auto_mark"] is True

    marked = region(client, H, bid, "Q22", "A", page=2)
    assert marked.status_code == 200, marked.text
    assert marked.json()["result"]["questions"]["Q22"]["marks"] == "2"
    assert {m["examiner"] for m in marked.json()["marks"]} == {AUTO_MARK_ACTOR}

    referred = region(client, H, bid, "Q21", "A")
    assert referred.status_code == 200, referred.text
    workspace = referred.json()
    assert workspace["referred"] == {"Q21": reason}
    assert workspace["result"]["questions"]["Q21"]["state"] == "referred"
    assert {m["question_id"] for m in workspace["marks"]} == {"Q22"}
    requests = [call.args[0] for call in mark.call_args_list]        # one call per confirmed region
    assert [r.question_id for r in requests] == ["Q22", "Q21"]
    assert all(r.answer_image.startswith(b"\x89PNG") and r.answer_text is None for r in requests)
    with client.app.state.sessions() as s:
        operations = s.scalars(select(Operation).where(Operation.kind == "ws_auto_mark")).all()
        stored = next(o.args["result"] for o in operations if o.args["question_id"] == "Q22")
    assert (stored["model"], stored["model_version"]) == ("fake", "scripted-test")
    assert (stored["threshold"], stored["confidence"]) == (.95, .99)
    assert [(a["step_id"], a["evidence"], a["confidence"]) for a in stored["steps"]] == [
        ("S1", "Visible work", .99), ("S2", "Visible work", .99)]
    assert "timings_ms" not in stored
    blocked = signoff(client, H, bid)
    assert blocked.status_code == 409 and "unresolved questions: ['Q21']" in blocked.json()["detail"]["reasons"]
    unpublished = client.post(publish_url, headers=H["admin"])
    assert unpublished.status_code == 409 and "finalised evaluation" in unpublished.json()["detail"]

    # The screen disables step buttons while referred: resolve first, then mark.
    resolved = client.post(f"/api/booklets/{bid}/questions/Q21/resolve", headers=H["teacher"], json={
        "op_id": op(), "expected_revision": workspace["revisions"]["Q21"], "note": "Teacher verified the scan",
    })
    assert resolved.status_code == 200, resolved.text
    blocked = signoff(client, H, bid)                                  # resolved but still unmarked
    assert blocked.status_code == 409 and "unresolved questions: ['Q21']" in blocked.json()["detail"]["reasons"]
    for step_id in ("A1", "A2", "A3"):
        graded = step(client, H, bid, "Q21", "A", step_id, "award")
        assert graded.status_code == 200, graded.text
    override = step(client, H, bid, "Q22", "A", "S2", "no_award", reason="Synthetic teacher correction")
    assert override.status_code == 200, override.text
    assert override.json()["result"]["unresolved"] == []
    unpublished = client.post(publish_url, headers=H["admin"])
    assert unpublished.status_code == 409 and "finalised evaluation" in unpublished.json()["detail"]

    signed = signoff(client, H, bid)
    assert signed.status_code == 200, signed.text
    assert client.post(publish_url, headers=H["teacher"]).status_code == 403
    published = client.post(publish_url, headers=H["admin"])
    assert published.status_code == 200, published.text
    assert published.json()["published"] is True

    report = client.get(f"/api/booklets/{bid}/report", headers=H["teacher"]).json()
    assert (report["signed_by"], report["published_by"]) == ("teacher", "admin")
    assert (report["total"], report["max_total"]) == ("3", "4")
    questions = {q["question_id"]: q for q in report["questions"]}
    assert {qid: q["marks"] for qid, q in questions.items()} == {"Q21": "2", "Q22": "1"}
    assert [(s["step_id"], s["awarded"], s["examiner"]) for s in questions["Q22"]["steps"]] == [
        ("S1", "1", AUTO_MARK_ACTOR),
        ("S2", "0", "teacher"),
    ]
    assert [(s["step_id"], s["decision"], s["examiner"]) for s in questions["Q21"]["steps"]] == [
        (step_id, "award", "teacher") for step_id in ("A1", "A2", "A3")]
    assert mark.call_count == 2                      # nothing after region confirmation marks again
    audit = client.get("/api/audit", headers=H["admin"], params={"booklet_id": booklet["booklet_id"]}).json()
    assert audit["verified"] is True
    assert [e["data"]["question_id"] for e in audit["entries"] if e["action"] == "auto_mark_recorded"] == ["Q22", "Q21"]
