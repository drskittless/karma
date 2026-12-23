"""API and integration tests for karma_web (synthetic data only). Each test gets a fresh database and store."""
from __future__ import annotations

import csv
import uuid
from threading import Thread

import pytest
from fastapi.testclient import TestClient

from karma.access import Role
from karma_web import auth, demo
from karma_web.api import create_app
from karma_web.config import Settings
from karma_web.db import SchemeRow, make_engine, make_sessionmaker
from karma_web.routers import results
from karma_web.state import PersistentAudit, begin_write

PW = "test-password-123"
USERS = {"admin": Role.ADMIN, "scanner": Role.SCANNER, "teacher": Role.TEACHER, "teacher2": Role.TEACHER}
ASSIGNED = ("teacher", "scanner")            # test exams are assigned to these; teacher2 stays unassigned


class Client(TestClient):
    """Test convenience: every exam the admin creates is assigned to `teacher` and `scanner` (assignment scoping is
    tested separately with `teacher2`, who is never assigned)."""
    def post(self, url, *a, **kw):
        r = super().post(url, *a, **kw)
        if url == "/api/exams" and r.status_code == 200:
            ids = [u["id"] for u in super().get("/api/users", headers=kw["headers"]).json()
                   if u["username"] in ASSIGNED]
            assert super().put(f"/api/exams/{r.json()['id']}/assignments", json={"user_ids": ids},
                               headers=kw["headers"]).status_code == 200
        return r


def op() -> str:
    return uuid.uuid4().hex


@pytest.fixture
def settings(tmp_path):
    return Settings(app_dir=tmp_path, database_url="", render_dpi=72, session_hours=1, max_upload_mb=20,
                    hwr_model="", job_mode="inline", allowed_origins=("http://localhost:5173",))


@pytest.fixture
def client(settings):
    app = create_app(settings)
    S = make_sessionmaker(make_engine(settings.db_url))
    with S() as s:
        for name, role in USERS.items():
            auth.create_user(s, name, PW, role)
        s.commit()
    return Client(app)


def h(client, user):
    r = client.post("/api/auth/login", json={"username": user, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def H(client):
    return {u: h(client, u) for u in USERS}


def setup_exam(client, H, signed=True):
    e = client.post("/api/exams", json={"set_id": "X-MATHS-STD-041-SQP-2025-26", "title": "Synthetic maths",
                                        "expected_pages": 4}, headers=H["admin"]).json()
    client.post(f"/api/exams/{e['id']}/question-paper", files={"file": ("qp.pdf", demo.question_paper_pdf())},
                headers=H["admin"])
    r = client.post(f"/api/exams/{e['id']}/scheme-pdf", files={"file": ("ms.pdf", demo.scheme_pdf())},
                    headers=H["admin"])
    assert r.json()["text_chars"] > 50
    sc = client.post(f"/api/exams/{e['id']}/schemes", json={"version": "v1", "doc": demo.scheme_doc()},
                     headers=H["admin"]).json()
    if signed:
        r = client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"])
        assert r.status_code == 200, r.text
    return e, sc


def upload_booklet(client, H, exam_id, bid="BK0001"):
    r = client.post(f"/api/exams/{exam_id}/booklets", data={"booklet_id": bid},
                    files={"file": ("b.pdf", demo.booklet_pdf(bid))}, headers=H["scanner"])
    assert r.status_code == 200, r.text
    return r.json()


def ready_booklet(client, H):
    e, sc = setup_exam(client, H)
    b = upload_booklet(client, H, e["id"])
    client.post(f"/api/booklets/{b['id']}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{b['id']}/release", headers=H["scanner"]).status_code == 200
    assert client.post(f"/api/booklets/{b['id']}/start-marking", headers=H["teacher"]).status_code == 200
    return e, b


def ws(client, H, bid):
    return client.get(f"/api/booklets/{bid}/workspace", headers=H["teacher"]).json()


def region(client, H, bid, q, o, page=1, user="teacher"):
    w = ws(client, H, bid)
    return client.post(f"/api/booklets/{bid}/regions", json={
        "op_id": op(), "expected_revision": w["revisions"][q], "page_no": page, "revision": 1,
        "x": 0.05, "y": 0.05, "w": 0.9, "h": 0.4, "question_id": q, "option_id": o}, headers=H[user])


def step(client, H, bid, q, o, s, decision, reason="", user="teacher", op_id=None, rev=None):
    w = ws(client, H, bid)
    return client.post(f"/api/booklets/{bid}/steps", json={
        "op_id": op_id or op(), "expected_revision": w["revisions"][q] if rev is None else rev, "question_id": q,
        "option_id": o, "step_id": s, "decision": decision, "reason": reason}, headers=H[user])


def mark_all(client, H, bid, q22=("award", "no_award")):
    region(client, H, bid, "Q21", "A", page=1)
    for s in ("A1", "A2", "A3"):
        assert step(client, H, bid, "Q21", "A", s, "award").status_code == 200
    region(client, H, bid, "Q22", "A", page=2)
    for s, d in zip(("S1", "S2"), q22):
        assert step(client, H, bid, "Q22", "A", s, d).status_code == 200


def signoff(client, H, bid, user="teacher"):
    res = client.get(f"/api/booklets/{bid}/result", headers=H[user]).json()
    return client.post(f"/api/booklets/{bid}/signoff", json={"scheme_fingerprint": res["scheme_fingerprint"],
                                                             "questions": res["questions"]}, headers=H[user])


# ---------------------------------------------------------------------------------------------------------
def test_login_required_and_bad_password(client):
    assert client.get("/api/exams").status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong-one-123"}).status_code == 401


def test_full_flow_upload_to_marksheet(client, H):
    e, sc = setup_exam(client, H)
    b = upload_booklet(client, H, e["id"])
    assert [p["blank_suspected"] for p in b["pages"]] == [False, False, True, False]
    r = client.post(f"/api/booklets/{b['id']}/release", headers=H["scanner"])
    assert r.status_code == 409 and r.json()["detail"]["discrepancies"][0]["page_no"] == 3
    client.post(f"/api/booklets/{b['id']}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{b['id']}/release", headers=H["scanner"]).json()["released"]
    client.post(f"/api/booklets/{b['id']}/start-marking", headers=H["teacher"])
    mark_all(client, H, b["id"])
    res = client.get(f"/api/booklets/{b['id']}/result", headers=H["teacher"]).json()
    assert (res["total"], res["max_total"], res["unresolved"]) == ("3", "4", [])
    r = signoff(client, H, b["id"])
    assert r.status_code == 200 and r.json()["total"] == "3" and len(r.json()["receipt_token"]) == 64
    rep = client.get(f"/api/booklets/{b['id']}/report", headers=H["teacher"]).json()
    assert rep["percentage"] == 75.0 and rep["sections"] == [
        {"section": "B", "marks": "3", "max_marks": "4", "percentage": 75.0}]
    q22 = next(q for q in rep["questions"] if q["question_id"] == "Q22")
    assert [s["decision"] for s in q22["steps"]] == ["award", "no_award"]
    a = client.get("/api/audit", headers=H["admin"]).json()
    assert a["verified"] and any(x["action"] == "exported" for x in a["entries"])


def test_fractional_report_exports_round_after_summing(client, H):
    admin, teacher, scanner = (H[role] for role in ("admin", "teacher", "scanner"))
    r = client.post("/api/exams", json={"set_id": "THIRDS", "title": "Fractional marks", "expected_pages": 4,
                                        "pass_marks": "1.332"}, headers=admin)
    assert r.status_code == 200, r.text
    exam_id = r.json()["id"]
    r = client.post(f"/api/exams/{exam_id}/schemes", json={"version": "v1", "doc": {**demo.scheme_doc(), "tick": "1/3"}},
                    headers=admin)
    assert r.status_code == 200, r.text
    resp = client.post(f"/api/schemes/{r.json()['id']}/activate", headers=admin)
    assert resp.status_code == 200, resp.text
    bid = upload_booklet(client, H, exam_id)["id"]
    base = f"/api/booklets/{bid}"
    assert client.post(f"{base}/pages/3/blank", headers=scanner).status_code == 200
    assert client.post(f"{base}/release", headers=scanner).status_code == 200
    assert client.post(f"{base}/start-marking", headers=teacher).status_code == 200
    for q, step_ids, page, awarded in [("Q21", ("A1", "A2", "A3"), 1, 2), ("Q22", ("S1", "S2"), 2, 1)]:
        assert region(client, H, bid, q, "A", page=page).status_code == 200
        for i, step_id in enumerate(step_ids):
            decision = "award" if i < awarded else "no_award"
            assert step(client, H, bid, q, "A", step_id, decision).status_code == 200
    signed = signoff(client, H, bid)
    assert signed.status_code == 200, signed.text
    assert signed.json()["total"] == "1.33"

    r = client.get(f"{base}/report/download?format=json", headers=teacher)
    assert r.status_code == 200, r.text
    report = r.json()
    assert (report["total"], report["max_total"], report["percentage"]) == ("1.33", "2.67", 50.0)
    assert (report["passed"], report["pass_marks"]) == (True, "1.33")
    assert report["note"] == "The server recomputes marks under the signed scheme. A teacher signs off on the result."
    assert report["sections"] == [{"section": "B", "marks": "1.33", "max_marks": "2.67", "percentage": 50.0}]
    assert [q["marks"] for q in report["questions"]] == ["0.67", "0.67"]
    assert report["questions"][0]["steps"][0]["awarded"] == "0.33"

    r = client.get(f"{base}/report/download?format=csv", headers=teacher)
    assert r.status_code == 200, r.text
    rows = list(csv.reader(r.text.splitlines()))
    assert ["TOTAL", "1.33", "of", "2.67", "percentage", "50.0"] in rows
    assert any(row[:6] == ["Q21", "marked", "A", "0.67", "1.33", "A1"] and row[7:9] == ["0.33", "0.33"]
               for row in rows)

    results = f"/api/exams/{exam_id}/results"
    r = client.get(results, headers=admin)
    assert r.status_code == 200, r.text
    row, = r.json()
    assert (row["total"], row["max_marks"], row["pass_fail"]) == ("1.33", "2.67", "pass")

    r = client.get(f"{results}?format=csv", headers=admin)
    assert r.status_code == 200, r.text
    row, = csv.DictReader(r.text.splitlines()[1:])
    assert (row["total"], row["max_marks"], row["pass_fail"]) == ("1.33", "2.67", "pass")

    r = client.get(f"/api/exams/{exam_id}/stats", headers=admin)
    assert r.status_code == 200, r.text
    stats = r.json()
    assert [stats[key] for key in ("mean", "median", "min", "max")] == [1.33] * 4
    assert (stats["passed"], stats["failed"]) == (1, 0)


def test_scheme_prefill_from_pdf_text_needs_marks_before_activation(client, H):
    e, _ = setup_exam(client, H, signed=False)
    d = client.post(f"/api/exams/{e['id']}/schemes", json={"version": "draft-pdf", "prefill_from_pdf": True},
                    headers=H["admin"]).json()
    assert [q["id"] for q in d["doc"]["questions"]] == ["Q21", "Q22"]
    assert d["incomplete"]                                            # marks are never guessed
    r = client.post(f"/api/schemes/{d['id']}/activate", headers=H["admin"])
    assert r.status_code == 422 and r.json()["detail"]["problems"]


def test_scheme_lifecycle_rules(client, H):
    e, sc = setup_exam(client, H, signed=False)
    b = upload_booklet(client, H, e["id"])
    client.post(f"/api/booklets/{b['id']}/pages/3/blank", headers=H["scanner"])
    client.post(f"/api/booklets/{b['id']}/release", headers=H["scanner"])
    r = client.post(f"/api/booklets/{b['id']}/start-marking", headers=H["teacher"])
    assert r.status_code == 409 and "signed" in r.json()["detail"]   # no marking on an unactivated scheme
    for who in ("teacher", "scanner"):                                # only the admin activates
        assert client.post(f"/api/schemes/{sc['id']}/activate", headers=H[who]).status_code == 403
        assert client.put(f"/api/schemes/{sc['id']}", json={"doc": demo.scheme_doc()},
                          headers=H[who]).status_code == 403
    assert client.post(f"/api/schemes/{sc['id']}/review", headers=H["admin"]).status_code in (404, 405)
    assert client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"]).json()["status"] == "signed"
    r = client.put(f"/api/schemes/{sc['id']}", json={"doc": demo.scheme_doc()}, headers=H["admin"])
    assert r.status_code == 409                                       # immutable once active
    assert client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"]).status_code == 409
    assert client.post(f"/api/booklets/{b['id']}/start-marking", headers=H["teacher"]).status_code == 200


def test_activation_checks_exam_maximum_marks(client, H):
    e = client.post("/api/exams", json={"set_id": "S-MAX", "title": "t", "expected_pages": 4, "max_marks": "80"},
                    headers=H["admin"]).json()
    sc = client.post(f"/api/exams/{e['id']}/schemes", json={"version": "v1", "doc": demo.scheme_doc()},
                     headers=H["admin"]).json()
    r = client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"])
    assert r.status_code == 422 and "does not match" in r.json()["detail"]["problems"][0]
    client.put(f"/api/exams/{e['id']}", json={"max_marks": "4"}, headers=H["admin"])
    assert client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"]).status_code == 200


@pytest.mark.parametrize(("legacy", "missing"), [
    (False, False), (True, False), (False, True),
], ids=["same-admin", "legacy-reviewer", "missing-fingerprint"])
def test_marking_replay_rejects_unverified_signed_scheme(client, H, legacy, missing):
    exam, b = ready_booklet(client, H)
    with client.app.state.sessions() as s:
        row = s.query(SchemeRow).filter_by(exam_id=exam["id"], version="v1").one()
        assert row.fingerprint and row.reviewer == row.signer
        if legacy:
            row.reviewer = "legacy-reviewer"
        s.commit()

    url = f"/api/booklets/{b['id']}/workspace"
    assert client.get(url, headers=H["teacher"]).status_code == 200
    with client.app.state.sessions() as s:
        row = s.query(SchemeRow).filter_by(exam_id=exam["id"], version="v1").one()
        if missing:
            row.fingerprint = None
        else:
            row.doc = {**row.doc, "tick": "1/4"}
        s.commit()

    resp = client.get(url, headers=H["teacher"])
    assert resp.status_code == 422, resp.text
    assert "fingerprint" in resp.json()["detail"].lower()


def test_zero_mark_distinct_from_blank_and_missing(client, H):
    e, b = ready_booklet(client, H)
    region(client, H, b["id"], "Q21", "A")
    for s in ("A1", "A2", "A3"):
        step(client, H, b["id"], "Q21", "A", s, "no_award")
    w = ws(client, H, b["id"])
    q22 = w["revisions"]["Q22"]
    res = w["result"]["questions"]
    assert (res["Q21"]["state"], res["Q21"]["marks"]) == ("marked", "0")
    assert res["Q22"]["state"] == "pending"
    assert signoff(client, H, b["id"]).status_code == 409             # missing decision blocks export
    client.post(f"/api/booklets/{b['id']}/questions/Q22/blank", json={"op_id": op(), "expected_revision": q22},
                headers=H["teacher"])
    res = client.get(f"/api/booklets/{b['id']}/result", headers=H["teacher"]).json()["questions"]
    assert res["Q22"]["state"] == "confirmed_blank" and res["Q21"]["state"] == "marked"
    assert signoff(client, H, b["id"]).status_code == 200


def test_or_both_attempted_is_referred_until_lead_rules(client, H):
    e, b = ready_booklet(client, H)
    mark_all(client, H, b["id"])
    region(client, H, b["id"], "Q21", "B", page=2)
    res = client.get(f"/api/booklets/{b['id']}/result", headers=H["teacher"]).json()
    assert res["questions"]["Q21"]["state"] == "referred" and res["questions"]["Q21"]["ticks"] == 0
    r = signoff(client, H, b["id"])
    assert r.status_code == 409 and any("unresolved" in x for x in r.json()["detail"]["reasons"])
    rev = ws(client, H, b["id"])["revisions"]["Q21"]
    body = {"op_id": op(), "expected_revision": rev, "option_id": "A", "note": "authority instruction: mark A"}
    assert client.post(f"/api/booklets/{b['id']}/questions/Q21/adjudicate-option", json=body,
                       headers=H["admin"]).status_code == 403        # admins never mark
    r = client.post(f"/api/booklets/{b['id']}/questions/Q21/adjudicate-option", json=body, headers=H["teacher"])
    assert r.json()["result"]["questions"]["Q21"]["excluded_options"] == ["B"]
    assert signoff(client, H, b["id"]).status_code == 200


def test_stale_revision_conflict_and_idempotent_replay(client, H):
    e, b = ready_booklet(client, H)
    region(client, H, b["id"], "Q21", "A")
    rev = ws(client, H, b["id"])["revisions"]["Q21"]
    oid = op()
    assert step(client, H, b["id"], "Q21", "A", "A1", "award", op_id=oid, rev=rev).status_code == 200
    again = step(client, H, b["id"], "Q21", "A", "A1", "award", op_id=oid, rev=rev)   # network retry
    assert again.status_code == 200 and ws(client, H, b["id"])["revisions"]["Q21"] == rev + 1
    stale = step(client, H, b["id"], "Q21", "A", "A2", "award", rev=rev)              # edited elsewhere
    assert stale.status_code == 409


def test_role_permissions(client, H):
    e, b = ready_booklet(client, H)
    assert region(client, H, b["id"], "Q21", "A", user="scanner").status_code == 403
    assert region(client, H, b["id"], "Q21", "A", user="admin").status_code == 403      # admin never marks
    for who in ("teacher", "scanner"):
        assert client.post("/api/exams", json={"set_id": "S2", "title": "t", "expected_pages": 2},
                           headers=H[who]).status_code == 403
        assert client.get("/api/users", headers=H[who]).status_code == 403
        assert client.post(f"/api/exams/{e['id']}/close", json={"reason": "done here"}, headers=H[who]).status_code == 403
    # scanner: no answer key, scheme, workspace, marks, results or audit
    sc_id = client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["schemes"][0]["id"]
    for url in (f"/api/schemes/{sc_id}", f"/api/exams/{e['id']}/scheme-text", f"/api/booklets/{b['id']}/workspace",
                f"/api/booklets/{b['id']}/result", f"/api/booklets/{b['id']}/report",
                f"/api/booklets/{b['id']}/proposals", "/api/audit", f"/api/exams/{e['id']}/results",
                f"/api/exams/{e['id']}/stats"):
        assert client.get(url, headers=H["scanner"]).status_code == 403, url
    ex = client.get(f"/api/exams/{e['id']}", headers=H["scanner"]).json()
    assert ex["schemes"] == [] and ex["documents"] == {} and ex["scheme_pdf_sha"] is None
    assert "total" not in client.get("/api/booklets", headers=H["scanner"]).json()[0]
    assert client.get("/api/health", headers=H["admin"]).json().get("gate4") is None
    for url in ("/api/gate4", "/api/schemes/1/review"):                       # Gate 4 and review are gone
        assert client.get(url, headers=H["admin"]).status_code in (404, 405)


def test_hold_needs_reason_and_steps_need_a_region(client, H):
    e, b = ready_booklet(client, H)
    assert step(client, H, b["id"], "Q21", "A", "A1", "award").status_code == 422   # no region drawn yet
    region(client, H, b["id"], "Q21", "A")
    assert step(client, H, b["id"], "Q21", "A", "A1", "hold").status_code == 422
    assert step(client, H, b["id"], "Q21", "A", "A1", "hold", reason="digit obscured").status_code == 200
    assert step(client, H, b["id"], "Q21", "A", "ZZ", "award").status_code == 422   # unknown step


def test_rescan_invalidates_marks_and_makes_report_stale(client, H):
    e, b = ready_booklet(client, H)
    mark_all(client, H, b["id"])
    assert signoff(client, H, b["id"]).status_code == 200
    r = client.post(f"/api/booklets/{b['id']}/pages/1/rescan", data={"reason": "page 1 skewed"},
                    files={"file": ("p1.pdf", demo.booklet_pdf("BK0001", pages=1, seed=7))}, headers=H["scanner"])
    assert r.status_code == 200 and not r.json()["released"]
    assert client.get(f"/api/booklets/{b['id']}/report", headers=H["teacher"]).status_code == 409
    w = ws(client, H, b["id"])
    assert {m["step_id"] for m in w["invalidated"]} == {"A1", "A2", "A3"}
    assert w["result"]["questions"]["Q21"]["state"] == "pending"
    assert any(rg["stale"] for rg in w["regions"])


def test_ai_suggestions_hidden_unless_exam_setting_enabled(client, H):
    e, b = ready_booklet(client, H)
    region(client, H, b["id"], "Q21", "A")
    rid = ws(client, H, b["id"])["regions"][0]["id"]
    client.post(f"/api/regions/{rid}/transcription", json={"text": "t60 = 8 + 59*2 = 126\nt51 = 108"},
                headers=H["teacher"])
    r = client.get(f"/api/booklets/{b['id']}/proposals", headers=H["teacher"])
    assert r.status_code == 403 and "not enabled" in r.json()["detail"]
    assert ws(client, H, b["id"])["machine_marks"].startswith("AI suggestions are not enabled")
    assert client.post(f"/api/booklets/{b['id']}/ai-evaluate", headers=H["teacher"]).status_code == 409
    ai = f"/api/exams/{e['id']}/ai"
    assert client.post(ai, json={"enabled": True, "authorisation_ref": "REF-1", "confirm": False},
                       headers=H["admin"]).status_code == 422                     # needs confirmation
    assert client.post(ai, json={"enabled": True, "authorisation_ref": "BOARD-AUTH-1", "confirm": True},
                       headers=H["teacher"]).status_code == 403                   # admin setting
    client.post(ai, json={"enabled": True, "authorisation_ref": "BOARD-AUTH-2027-001", "confirm": True},
                headers=H["admin"])
    assert ws(client, H, b["id"])["machine_marks"].startswith("visible")
    assert client.post(f"/api/booklets/{b['id']}/ai-evaluate", headers=H["admin"]).status_code == 403
    assert client.post(f"/api/booklets/{b['id']}/ai-evaluate", headers=H["teacher"]).status_code == 200
    props = {p["item_id"]: p for p in client.get(f"/api/booklets/{b['id']}/proposals", headers=H["teacher"]).json()}
    assert props["A1"]["proposal"] == "evidenced" and props["A2"]["proposal"] == "evidenced"
    # proposals never change official marks
    assert client.get(f"/api/booklets/{b['id']}/result", headers=H["teacher"]).json()["questions"]["Q21"][
        "state"] == "pending"
    client.post(ai, json={"enabled": False}, headers=H["admin"])                   # switched off again
    assert client.get(f"/api/booklets/{b['id']}/proposals", headers=H["teacher"]).status_code == 403
    actions = [x["action"] for x in client.get("/api/audit?limit=2000", headers=H["admin"]).json()["entries"]]
    assert "ai_suggestions_enabled" in actions and "ai_suggestions_disabled" in actions


def test_machine_reading_off_keeps_manual_transcription(client, H):
    e, b = ready_booklet(client, H)
    region(client, H, b["id"], "Q21", "A")
    rid = ws(client, H, b["id"])["regions"][0]["id"]
    assert client.post(f"/api/regions/{rid}/machine-reading", headers=H["teacher"]).status_code == 503
    client.post(f"/api/regions/{rid}/transcription", json={"text": "t60 = 126"}, headers=H["teacher"])
    assert ws(client, H, b["id"])["regions"][0]["transcription"] == "t60 = 126"


def test_upload_validation_and_duplicate_booklet_quarantined(client, H):
    e, _ = setup_exam(client, H)
    r = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "BK0002"},
                    files={"file": ("x.pdf", b"not a pdf at all")}, headers=H["scanner"])
    assert r.status_code == 415
    upload_booklet(client, H, e["id"], "BK0002")
    r = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "BK0002"},
                    files={"file": ("b.pdf", demo.booklet_pdf("BK0002"))}, headers=H["scanner"])
    assert r.status_code == 409
    a = client.get("/api/audit", headers=H["admin"]).json()
    assert any(x["action"] == "booklet_quarantined" for x in a["entries"])


def test_state_and_audit_survive_restart(client, H, settings):
    e, b = ready_booklet(client, H)
    mark_all(client, H, b["id"])
    before = ws(client, H, b["id"])
    c2 = TestClient(create_app(settings))                            # new process, same database and store
    h2 = h(c2, "teacher")
    after = c2.get(f"/api/booklets/{b['id']}/workspace", headers=h2).json()
    assert after["result"] == before["result"] and after["revisions"] == before["revisions"]
    assert c2.get("/api/audit?booklet_id=BK0001", headers=h2).json()["verified"]


def test_stored_page_images_are_served_and_checked(client, H, settings):
    e, b = ready_booklet(client, H)
    sha = b["pages"][0]["sha256"]
    r = client.get(f"/api/files/{sha}", headers=H["teacher"])
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert client.get(f"/api/files/{sha}").status_code == 401


def _standalone_question():
    return {
        "question_id": "Q1", "subject": "maths", "question_text": "What is 2 + 2?", "max_marks": "3/2",
        "steps": [
            {"id": "work", "description": "Show the sum", "kind": "maths_expr", "marks": 1},
            {"id": "answer", "description": "State the result", "kind": "maths_value", "marks": "0.5",
             "accepted": ["4"], "requires": ["work"]},
        ],
        "answer_text": "2 + 2 = 4",
    }


def test_mark_question_permissions_and_safe_default(client, H):
    path = "/api/mark-question"
    body = _standalone_question()
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers=H["scanner"]).status_code == 403
    for role in ("admin", "teacher2"):
        response = client.post(path, json=body, headers=H[role])
        assert response.status_code == 200
        result = response.json()
        assert (result["route"], result["marks"], result["max_marks"]) == ("teacher", None, "1.50")


def test_mark_question_validation(client):
    path = "/api/mark-question"
    headers = h(client, "teacher")
    body = _standalone_question()
    image_body = {**body, "answer_text": None}
    for invalid in (
        {**body, "answer_text": None},
        {**body, "answer_text": "  "},
        {**body, "answer_image": "both"},
        {**image_body, "answer_image": "!!"},
        {**image_body, "answer_image": "iVBORw0KGgo="},  # PNG header without a readable image
        {**body, "max_marks": "1e999999999999"},
        {**body, "max_marks": "1/0"},
        {**body, "max_marks": 1.5},
        {**body, "max_marks": 2},
        {**body, "max_marks": 0},
        {**body, "max_marks": "0.50", "steps": [{**body["steps"][0], "marks": 0}, body["steps"][1]]},
        {**body, "subject": "science"},
        {**body, "steps": [{**body["steps"][0], "kind": "unsupported"}, body["steps"][1]]},
        {**body, "steps": [{**body["steps"][0], "id": "answer"}, body["steps"][1]]},
        {**body, "steps": [{**body["steps"][0], "requires": ["absent"]}, body["steps"][1]]},
        {**body, "steps": [{**body["steps"][0], "requires": ["answer"]}, body["steps"][1]]},
        {**body, "answer_image": {"private_answer_input": "redact me"}},
    ):
        response = client.post(path, json=invalid, headers=headers)
        assert response.status_code == 422, response.text
        assert "redact me" not in response.text


def test_mark_question_upload_limits(client):
    from dataclasses import replace

    client.app.state.settings = replace(client.app.state.settings, max_upload_mb=1)
    path = "/api/mark-question"
    headers = h(client, "teacher")
    body = {**_standalone_question(), "answer_text": None, "answer_image": "A" * (2 * 1024 * 1024)}
    response = client.post(path, json=body, headers=headers)
    assert response.status_code == 413 and response.json()["detail"] == "answer image is too large"
    response = client.post(path, content=b" " * (6 * 1024 * 1024), headers=headers)
    assert response.status_code == 413 and response.json()["detail"] == "marking request is too large"


def test_mark_question_image_awards_and_service_failure(client):
    import base64
    import io
    from dataclasses import replace
    from fractions import Fraction

    from PIL import Image

    from karma.contracts import FakeMarkingService, MarkResult, StepAward
    from karma_web.routers.machine import get_marking_service

    stream = io.BytesIO()
    Image.new("RGB", (8, 6), "white").save(stream, "PNG")
    body = {**_standalone_question(), "answer_text": None,
            "answer_image": base64.b64encode(stream.getvalue()).decode("ascii")}
    scripted = MarkResult(
        question_id="Q1", marks=Fraction(3, 2), max_marks=Fraction(3, 2), route="auto", confidence=.98,
        steps=(StepAward("work", Fraction(1), "2 + 2", .98, (0., 0., .5, .5)),
               StepAward("answer", Fraction(1, 2), "4", .99)),
        reason="Both steps supported", model="fake", model_version="test", threshold=.95, timings_ms={"total": 7},
    )

    class CheckingService(FakeMarkingService):
        def mark(self, req):
            assert req.answer_text is None
            with Image.open(io.BytesIO(req.answer_image)) as img:
                assert img.format == "PNG" and img.size == (8, 6)
            assert req.max_marks == Fraction(3, 2)
            assert req.steps[1].accepted == ("4",) and req.steps[1].requires == ("work",)
            return super().mark(req)

    class FailingService:
        def mark(self, req):
            raise RuntimeError("private service error")

    path = "/api/mark-question"
    headers = h(client, "teacher")
    client.app.dependency_overrides[get_marking_service] = lambda: CheckingService({"Q1": scripted})
    response = client.post(path, json=body, headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "question_id": "Q1", "route": "auto", "marks": "1.50", "suggested_marks": None, "max_marks": "1.50",
        "confidence": .98, "steps": [
            {"step": "work", "awarded": "1", "suggested": None, "evidence_text": "2 + 2", "confidence": .98,
             "box": [0., 0., .5, .5]},
            {"step": "answer", "awarded": "0.50", "suggested": None, "evidence_text": "4", "confidence": .99,
             "box": None},
        ],
        "reason": "Both steps supported", "model": "fake", "model_version": "test", "threshold": .95,
        "timings": {"total": 7}, "lines_read": [], "provisional": True,
    }
    for service in (FailingService(), CheckingService({"Q1": replace(scripted, marks=Fraction(1))})):
        client.app.dependency_overrides[get_marking_service] = lambda: service
        response = client.post(path, json=body, headers=headers)
        assert response.status_code == 200
        result = response.json()
        assert (result["route"], result["marks"], result["steps"]) == ("teacher", None, [])
        assert "private service error" not in response.text


def test_signoff_keeps_the_audit_chain_when_another_process_writes(client, H, monkeypatch):
    """The document worker appends to the same chain from its own process, outside WRITE_LOCK."""
    e, b = ready_booklet(client, H)
    mark_all(client, H, b["id"])
    export, writers = results.export, []

    def worker_write():
        with client.app.state.sessions.begin() as s:
            begin_write(s)
            log = PersistentAudit(s)
            log.append("system", "synthetic_worker_entry")
            log.flush()

    def export_while_the_worker_writes(*args):
        writers.append(Thread(target=worker_write))
        writers[0].start()
        writers[0].join(0.5)
        return export(*args)

    monkeypatch.setattr(results, "export", export_while_the_worker_writes)
    try:
        r = signoff(client, H, b["id"])
    finally:
        for t in writers:
            t.join(10)
    assert r.status_code == 200, r.text
    log = client.get("/api/audit?limit=2000", headers=H["admin"]).json()
    assert log["verified"] and {"exported", "synthetic_worker_entry"} <= {x["action"] for x in log["entries"]}
