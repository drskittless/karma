"""Three-role workflow (D27): Admin, Teacher, Scanner. Synthetic data only. Numbers refer to the acceptance list in
../KARMA_DOCS/reference/PROJECT_SPEC.md section 11 (the former KARMA_PROJECT.md §9 list)."""
from __future__ import annotations

import io
import zipfile

from sqlalchemy import create_engine, text

from karma_web import demo
from tests.test_web_api import (H, client, mark_all, ready_booklet, settings, setup_exam,  # noqa: F401
                                signoff, upload_booklet, ws)


def _png_page() -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (800, 1100), "white")
    ImageDraw.Draw(img).text((60, 60), "21. t60 = 8 + 59*2 = 126", fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_06_teacher_uploads_and_evaluates_without_a_scanner(client, H):
    e, _ = setup_exam(client, H)
    r = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "BK0001", "roll_number": "2611042"},
                    files={"file": ("b.pdf", demo.booklet_pdf("BK0001"))}, headers=H["teacher"])
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["roll_number"] == "2611042"
    client.post(f"/api/booklets/{b['id']}/pages/3/blank", headers=H["teacher"])
    assert client.post(f"/api/booklets/{b['id']}/release", headers=H["teacher"]).json()["released"]
    assert client.post(f"/api/booklets/{b['id']}/start-marking", headers=H["teacher"]).status_code == 200
    mark_all(client, H, b["id"])
    assert signoff(client, H, b["id"]).status_code == 200
    r = client.patch(f"/api/booklets/{b['id']}", json={"roll_number": "2611043"}, headers=H["teacher"])
    assert r.json()["roll_number"] == "2611043"


def test_image_upload_and_duplicate_file_does_not_create_a_second_booklet(client, H):
    e, _ = setup_exam(client, H)
    r = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "IMG01"},
                    files={"file": ("p.png", _png_page())}, headers=H["teacher"])
    assert r.status_code == 200 and len(r.json()["pages"]) == 1
    pdf = demo.booklet_pdf("BK0001")
    assert client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "BK0001"},
                       files={"file": ("b.pdf", pdf)}, headers=H["scanner"]).status_code == 200
    r = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": "BK0099"},   # same file, new ID
                    files={"file": ("b.pdf", pdf)}, headers=H["teacher"])
    assert r.status_code == 409 and "already uploaded as booklet BK0001" in r.json()["detail"]
    assert [x["booklet_id"] for x in client.get("/api/booklets", headers=H["admin"]).json()] == ["IMG01", "BK0001"]


def test_assignment_scoping_blocks_unassigned_teacher(client, H):
    e, b = ready_booklet(client, H)
    assert client.get("/api/exams", headers=H["teacher2"]).json() == []
    assert client.get("/api/booklets", headers=H["teacher2"]).json() == []
    for url in (f"/api/exams/{e['id']}", f"/api/booklets/{b['id']}", f"/api/booklets/{b['id']}/workspace",
                f"/api/documents/{b['document']['doc_id']}", f"/api/audit?booklet_id={b['booklet_id']}"):
        assert client.get(url, headers=H["teacher2"]).status_code == 403, url
    assert client.get(f"/api/files/{b['pages'][0]['sha256']}", headers=H["teacher2"]).status_code == 404
    assert client.get(f"/api/files/{b['pages'][0]['sha256']}", headers=H["teacher"]).status_code == 200
    # the admin assigns teacher2; access follows
    users = {u["username"]: u["id"] for u in client.get("/api/users", headers=H["admin"]).json()}
    cur = client.get(f"/api/exams/{e['id']}/assignments", headers=H["admin"]).json()
    client.put(f"/api/exams/{e['id']}/assignments", json={"user_ids": cur + [users["teacher2"]]}, headers=H["admin"])
    assert client.get(f"/api/booklets/{b['id']}/workspace", headers=H["teacher2"]).status_code == 200
    assert client.put(f"/api/exams/{e['id']}/assignments", json={"user_ids": [users["admin"]]},
                      headers=H["admin"]).status_code == 422                        # admins are not assigned


def test_scanner_never_sees_official_documents(client, H):
    e, b = ready_booklet(client, H)
    key = client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["documents"]["answer_key"]
    assert client.get(f"/api/documents/{key['doc_id']}", headers=H["scanner"]).status_code == 403
    assert client.get(f"/api/files/{key['sha256']}", headers=H["scanner"]).status_code == 403
    assert client.get(f"/api/files/{key['sha256']}", headers=H["teacher"]).status_code == 200       # read-only
    kinds = {d["kind"] for d in client.get(f"/api/exams/{e['id']}/documents", headers=H["scanner"]).json()}
    assert kinds == {"answer_booklet"}


def test_17_rescan_request_flow_invalidates_marks(client, H):
    e, b = ready_booklet(client, H)
    mark_all(client, H, b["id"])
    url = f"/api/booklets/{b['id']}/rescan-requests"
    assert client.post(url, json={"page_no": 1, "reason": "page cut"}, headers=H["scanner"]).status_code == 403
    rq = client.post(url, json={"page_no": 1, "reason": "right edge cut off"}, headers=H["teacher"]).json()
    assert rq["status"] == "open"
    assert [x["id"] for x in client.get("/api/rescan-requests", headers=H["scanner"]).json()] == [rq["id"]]
    pdf = demo.booklet_pdf("BK0001", pages=1, seed=7)
    assert client.post(f"/api/booklets/{b['id']}/pages/1/rescan", data={"reason": "rescanned on request"},
                       files={"file": ("p1.pdf", pdf)}, headers=H["teacher"]).status_code == 403   # scanner only
    assert client.post(f"/api/booklets/{b['id']}/pages/1/rescan", data={"reason": "rescanned on request"},
                       files={"file": ("p1.pdf", pdf)}, headers=H["scanner"]).status_code == 200
    assert client.get("/api/rescan-requests", headers=H["scanner"]).json() == []
    done = client.get("/api/rescan-requests?status=done", headers=H["teacher"]).json()[0]
    assert done["completed_by"] == "scanner" and done["new_revision"] == 2
    w = ws(client, H, b["id"])
    assert {m["step_id"] for m in w["invalidated"]} == {"A1", "A2", "A3"}
    assert w["rescan_requests"][0]["status"] == "done"


def test_remarks_rotation_and_quality(client, H):
    e, b = ready_booklet(client, H)
    r = client.post(f"/api/booklets/{b['id']}/questions/Q21/remark", json={"text": "method correct, slip in line 2"},
                    headers=H["teacher"])
    assert r.json()["remarks"]["Q21"]["text"] == "method correct, slip in line 2"
    assert client.post(f"/api/booklets/{b['id']}/questions/Q21/remark", json={"text": "x"},
                       headers=H["scanner"]).status_code == 403
    rot = f"/api/booklets/{b['id']}/pages/4/rotate"
    assert client.post(rot, json={"revision": 1, "degrees": 45}, headers=H["scanner"]).status_code == 422
    assert client.post(rot, json={"revision": 1, "degrees": 90}, headers=H["scanner"]).status_code == 200
    pages = client.get(f"/api/documents/{b['document']['doc_id']}", headers=H["teacher"]).json()["page_details"]
    p4 = next(p for p in pages if p["page_no"] == 4)
    assert p4["rotation"] == 90 and p4["view_sha"] != p4["image_sha"] and "sharpness" in p4["quality"]
    client.post(rot, json={"revision": 1, "degrees": 270}, headers=H["scanner"])   # back to the original
    p4 = next(p for p in client.get(f"/api/documents/{b['document']['doc_id']}", headers=H["teacher"]).json()
              ["page_details"] if p["page_no"] == 4)
    assert p4["rotation"] == 0 and p4["view_sha"] == p4["image_sha"]
    from tests.test_web_api import region
    region(client, H, b["id"], "Q21", "A", page=1)
    assert client.post(f"/api/booklets/{b['id']}/pages/1/rotate", json={"revision": 1, "degrees": 90},
                       headers=H["scanner"]).status_code == 409                      # regions drawn


def test_10_16_finalise_return_publish_and_export(client, H):
    e, b = ready_booklet(client, H)
    mark_all(client, H, b["id"])
    res = client.get(f"/api/booklets/{b['id']}/result", headers=H["teacher"]).json()
    bad = {**res["questions"], "Q21": {**res["questions"]["Q21"], "ticks": 6}}      # tampered total
    r = client.post(f"/api/booklets/{b['id']}/signoff", json={"scheme_fingerprint": res["scheme_fingerprint"],
                                                              "questions": bad}, headers=H["teacher"])
    assert r.status_code == 409 and "total mismatch" in str(r.json())
    assert client.post(f"/api/booklets/{b['id']}/publish", headers=H["admin"]).status_code == 409   # not final
    assert signoff(client, H, b["id"]).status_code == 200
    assert signoff(client, H, b["id"], user="admin").status_code == 403                             # admin never marks
    assert client.post(f"/api/booklets/{b['id']}/publish", headers=H["teacher"]).status_code == 403
    r = client.post(f"/api/booklets/{b['id']}/return", json={"reason": "check Q22 step 2"}, headers=H["admin"])
    assert r.json()["returned"] and r.json()["total"] is None
    assert client.get(f"/api/booklets/{b['id']}/report", headers=H["teacher"]).status_code == 409
    assert signoff(client, H, b["id"]).status_code == 200                            # teacher re-finalises
    assert client.post(f"/api/booklets/{b['id']}/publish", headers=H["admin"]).json()["published"]
    assert client.post(f"/api/booklets/{b['id']}/return", json={"reason": "too late now"},
                       headers=H["admin"]).status_code == 409
    rep = client.get(f"/api/booklets/{b['id']}/report", headers=H["teacher"]).json()
    assert rep["published_by"] == "admin"
    rows = client.get(f"/api/exams/{e['id']}/results", headers=H["teacher"]).json()
    assert rows[0]["status"] == "published" and rows[0]["total"] == "3" and rows[0]["percentage"] == 75.0
    assert client.get(f"/api/exams/{e['id']}/results?format=csv", headers=H["teacher"]).status_code == 403
    csv = client.get(f"/api/exams/{e['id']}/results?format=csv", headers=H["admin"]).text
    assert "BK0001" in csv and "published" in csv
    x = client.get(f"/api/exams/{e['id']}/results?format=xlsx", headers=H["admin"]).content
    sheet = zipfile.ZipFile(io.BytesIO(x)).read("xl/worksheets/sheet1.xml").decode()
    assert "BK0001" in sheet
    st = client.get(f"/api/exams/{e['id']}/stats", headers=H["teacher"]).json()
    assert st["finalised"] == 1 and st["by_status"] == {"published": 1} and st["mean"] == 3.0
    actions = [a["action"] for a in client.get("/api/audit?limit=2000", headers=H["admin"]).json()["entries"]]
    for a in ("result_returned_to_teacher", "result_published", "scheme_activated", "exam_assignments_set"):
        assert a in actions


def test_admin_manages_users_and_exam_details(client, H):
    r = client.post("/api/users", json={"username": "tch3", "display_name": "Teacher Three", "role": "teacher",
                                        "password": "long-password-1"}, headers=H["admin"])
    assert r.status_code == 200
    assert client.post("/api/users", json={"username": "a2", "display_name": "x", "role": "admin",
                                           "password": "long-password-1"}, headers=H["admin"]).status_code == 422
    uid = r.json()["id"]
    assert client.patch(f"/api/users/{uid}", json={"role": "scanner"}, headers=H["admin"]).json()["role"] == "scanner"
    assert client.patch(f"/api/users/{uid}", json={"role": "scanner"}, headers=H["teacher"]).status_code == 403
    admin_id = next(u["id"] for u in client.get("/api/users", headers=H["admin"]).json() if u["username"] == "admin")
    assert client.patch(f"/api/users/{admin_id}", json={"active": False}, headers=H["admin"]).status_code == 409
    client.patch(f"/api/users/{uid}", json={"password": "another-long-pw"}, headers=H["admin"])
    assert client.post("/api/auth/login", json={"username": "tch3", "password": "another-long-pw"}).status_code == 200
    e = client.post("/api/exams", json={"set_id": "S9", "title": "Maths", "expected_pages": 4, "class_name": "X",
                                        "subject": "Mathematics", "session_name": "2026-27",
                                        "exam_date": "2027-03-10", "duration_minutes": 180, "max_marks": "80",
                                        "pass_marks": "27"}, headers=H["admin"]).json()
    assert (e["class_name"], e["duration_minutes"], e["pass_marks"], e["ai_suggestions"]) == ("X", 180, "27", False)
    assert client.put(f"/api/exams/{e['id']}", json={"subject": "Maths Std"}, headers=H["teacher"]).status_code == 403
    assert client.put(f"/api/exams/{e['id']}", json={"subject": "Maths Std"},
                      headers=H["admin"]).json()["subject"] == "Maths Std"


def test_13_migration_maps_old_roles_and_keeps_password_hashes(tmp_path):
    from alembic import command

    from karma_web.migrate import _config, upgrade
    url = f"sqlite:///{(tmp_path / 'old.db').as_posix()}"
    command.upgrade(_config(url), "cfcc7bf55069")                # schema just before the role redesign
    eng = create_engine(url)
    with eng.begin() as c:
        for name, role in (("adm", "admin"), ("ex1", "examiner"), ("mod1", "moderator"), ("sc1", "scanner"),
                           ("odd", "auditor")):
            c.execute(text("INSERT INTO users (username, display_name, role, pw_salt, pw_hash, active) "
                           "VALUES (:u, :u, :r, 'salt', :h, 1)"), {"u": name, "r": role, "h": f"hash-{name}"})
        c.execute(text("INSERT INTO exams (set_id, title, expected_pages, created_by, created_at, is_demo, "
                       "scheme_text) VALUES ('S', 't', 4, 'adm', CURRENT_TIMESTAMP, 0, '')"))
    eng.dispose()
    upgrade(url)
    assert list(tmp_path.glob("old.db.bak-cfcc7bf55069-*")), "backup made before the schema change"
    eng = create_engine(url)
    with eng.connect() as c:
        rows = {r.username: r for r in c.execute(text("SELECT * FROM users"))}
        assigned = {r[0] for r in c.execute(text(
            "SELECT u.username FROM exam_assignments a JOIN users u ON u.id = a.user_id"))}
        ai = c.execute(text("SELECT ai_suggestions FROM exams")).scalar()
    eng.dispose()
    assert {k: v.role for k, v in rows.items()} == {"adm": "admin", "ex1": "teacher", "mod1": "teacher",
                                                    "sc1": "scanner", "odd": "teacher"}
    assert not rows["ex1"].needs_review and rows["mod1"].needs_review and rows["odd"].needs_review
    assert not rows["odd"].active and rows["adm"].role == "admin"              # never auto-granted admin
    assert all(r.pw_hash == f"hash-{k}" for k, r in rows.items())
    assert assigned == {"ex1", "mod1", "sc1"} and ai == 0                     # AI never switched on by migration
    command.downgrade(_config(url), "cfcc7bf55069")                           # reversible
    eng = create_engine(url)
    with eng.connect() as c:
        back = dict(c.execute(text("SELECT username, role FROM users")).all())
    eng.dispose()
    assert back["ex1"] == "examiner" and back["mod1"] == "moderator" and back["adm"] == "admin"


def test_sheet_with_fewer_pages_than_the_exam_is_not_reported_missing(client, H):
    e, _ = setup_exam(client, H)                                   # exam says 4 pages
    r = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": ""},
                    files={"file": ("short.pdf", demo.booklet_pdf("S", pages=2))}, headers=H["scanner"])
    b = r.json()
    assert b["expected_pages"] == 2 and not [d for d in b["discrepancies"] if d["kind"] == "missing"]
    assert client.post(f"/api/booklets/{b['id']}/release", headers=H["scanner"]).json()["released"]


def test_exam_date_accepts_day_first_and_rejects_impossible_dates(client, H):
    e = client.post("/api/exams", json={"set_id": "S-DATE", "title": "t", "expected_pages": 2, "exam_date": "10/03/2027"},
                    headers=H["admin"]).json()
    assert e["exam_date"] == "2027-03-10"
    r = client.put(f"/api/exams/{e['id']}", json={"exam_date": "31/02/2027"}, headers=H["admin"])
    assert r.status_code == 422 and "not a real date" in r.text


def test_new_exam_is_assigned_to_every_active_teacher_and_scanner_by_default(client, H):
    from starlette.testclient import TestClient
    raw = TestClient.post                                    # bypass the test client's own assignment step
    e = raw(client, "/api/exams", json={"set_id": "S-AUTO", "title": "t", "expected_pages": 2},
            headers=H["admin"]).json()
    e = client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()
    assert e["assigned"]["teacher"] >= 2 and e["assigned"]["scanner"] >= 1
    assert any(x["id"] == e["id"] for x in client.get("/api/exams", headers=H["teacher2"]).json())
    e2 = raw(client, "/api/exams", json={"set_id": "S-NONE", "title": "t", "expected_pages": 2, "assign_all": False},
             headers=H["admin"]).json()
    assert client.get(f"/api/exams/{e2['id']}", headers=H["admin"]).json()["assigned"] == {"teacher": 0, "scanner": 0}


def test_admin_deletes_a_closed_exam_permanently(client, H, settings):
    from pathlib import Path

    from sqlalchemy import create_engine, func, select
    from sqlalchemy.orm import Session

    from karma_web.db import AuditRow, Booklet, DocumentPage, Operation, StoredFile
    e, b = ready_booklet(client, H)
    mark_all(client, H, b["id"])
    url = f"/api/exams/{e['id']}/delete"
    assert client.post(url, json={"confirm_set_id": e["set_id"]}, headers=H["admin"]).status_code == 409   # still open
    client.post(f"/api/exams/{e['id']}/close", json={"reason": "term over"}, headers=H["admin"])
    assert client.post(url, json={"confirm_set_id": e["set_id"]}, headers=H["teacher"]).status_code == 403
    assert client.post(url, json={"confirm_set_id": "WRONG"}, headers=H["admin"]).status_code == 422
    eng = create_engine(settings.db_url)
    with Session(eng) as s:
        paths = [Path(r.path) for r in s.scalars(select(StoredFile))]
    assert paths and all(p.exists() for p in paths)
    r = client.post(url, json={"confirm_set_id": e["set_id"]}, headers=H["admin"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["answer_sheets"] == 1 and out["files_removed"] == len(paths) and Path(out["backup"]).exists()
    assert not any(p.exists() for p in paths)
    with Session(eng) as s:
        for m in (Booklet, DocumentPage, Operation, StoredFile):
            assert s.scalar(select(func.count()).select_from(m)) == 0, m
        assert s.scalars(select(AuditRow.action).order_by(AuditRow.seq.desc())).first() == "exam_deleted"
    eng.dispose()
    assert client.get(f"/api/exams/{e['id']}", headers=H["admin"]).status_code == 404
    assert client.get("/api/audit", headers=H["admin"]).json()["verified"]


def test_exam_with_documents_still_processing_cannot_be_deleted(client, H, settings):
    from sqlalchemy import create_engine, update
    from sqlalchemy.orm import Session

    from karma_web.db import Document
    e, _ = ready_booklet(client, H)
    client.post(f"/api/exams/{e['id']}/close", json={"reason": "term over"}, headers=H["admin"])
    eng = create_engine(settings.db_url)
    with Session(eng) as s:
        s.execute(update(Document).where(Document.exam_id == e["id"]).values(status="queued"))
        s.commit()
    eng.dispose()
    r = client.post(f"/api/exams/{e['id']}/delete", json={"confirm_set_id": e["set_id"]}, headers=H["admin"])
    assert r.status_code == 409 and "still being processed" in r.json()["detail"]
