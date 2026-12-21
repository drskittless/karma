"""T032: per-exam handwriting reader (routing rule, admin-only override, audit, migration). No models needed."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine, inspect, text

from karma_web.db import Exam
from tests.test_web_api import H, client, settings  # noqa: F401  (pytest fixtures)


@pytest.mark.parametrize("subject,reader,kind", [
    ("Mathematics", "", "maths"), ("Maths (Basic)", "", "maths"), ("maths standard", "", "maths"),
    ("Applied MATHEMATICS", "", "maths"), ("Science", "", "text"), ("English", "", "text"), ("", "", "text"),
    ("Aftermath studies", "", "text"),                       # \bmath: a word must start with "math"
    ("Science", "maths", "maths"), ("Mathematics", "text", "text"),   # explicit override both ways
])
def test_reader_kind_routing_rule(subject, reader, kind):
    assert Exam(subject=subject, reader=reader).reader_kind() == kind


def _exam(client, H, subject="Mathematics"):
    r = client.post("/api/exams", json={"set_id": "RDR-1", "title": "t", "expected_pages": 4, "subject": subject},
                    headers=H["admin"])
    assert r.status_code == 200, r.text
    return r.json()


def test_exam_dto_reports_reader_from_subject(client, H):
    e = _exam(client, H, "Science")
    assert (e["reader"], e["reader_kind"]) == ("", "text")
    e = client.put(f"/api/exams/{e['id']}", json={"subject": "Mathematics"}, headers=H["admin"]).json()
    assert e["reader_kind"] == "maths"
    assert client.get(f"/api/exams/{e['id']}", headers=H["teacher"]).json()["reader_kind"] == "maths"


def test_admin_sets_reader_and_change_is_audited(client, H):
    e = _exam(client, H)
    r = client.put(f"/api/exams/{e['id']}/reader", json={"reader": "text"}, headers=H["admin"])
    assert r.status_code == 200 and (r.json()["reader"], r.json()["reader_kind"]) == ("text", "text")
    r = client.put(f"/api/exams/{e['id']}/reader", json={"reader": ""}, headers=H["admin"])
    assert (r.json()["reader"], r.json()["reader_kind"]) == ("", "maths")
    log = client.get("/api/audit?limit=2000", headers=H["admin"]).json()
    changes = [x["data"] for x in log["entries"] if x["action"] == "exam_reader_changed"]
    assert [(c["old"], c["new"], c["old_kind"], c["new_kind"]) for c in changes] == [
        ("", "text", "maths", "text"), ("text", "", "text", "maths")]
    assert all(c["set_id"] == "RDR-1" for c in changes) and log["verified"]


def test_teacher_and_scanner_cannot_change_reader(client, H):
    e = _exam(client, H)
    for who in ("teacher", "scanner"):
        assert client.put(f"/api/exams/{e['id']}/reader", json={"reader": "text"}, headers=H[who]).status_code == 403
    assert client.get(f"/api/exams/{e['id']}", headers=H["admin"]).json()["reader"] == ""


@pytest.mark.parametrize("bad", ["latex", "Maths", "auto", " text", None])
def test_invalid_reader_is_rejected(client, H, bad):
    e = _exam(client, H)
    assert client.put(f"/api/exams/{e['id']}/reader", json={"reader": bad}, headers=H["admin"]).status_code == 422


def test_migration_adds_reader_and_maths_lines(tmp_path):
    from alembic import command

    from karma_web.migrate import _config
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    command.upgrade(_config(url), "4395aaeaa186")                 # schema just before T032
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("INSERT INTO exams (set_id, title, expected_pages, created_by, created_at, is_demo, "
                       "scheme_text, subject) VALUES ('S', 't', 4, 'adm', CURRENT_TIMESTAMP, 0, '', 'Maths')"))
    eng.dispose()
    command.upgrade(_config(url), "head")
    eng = create_engine(url)
    cols = {t: {c["name"]: c for c in inspect(eng).get_columns(t)} for t in ("exams", "document_pages")}
    with eng.connect() as c:
        reader = c.execute(text("SELECT reader FROM exams")).scalar()
    eng.dispose()
    assert reader == "" and not cols["exams"]["reader"]["nullable"]
    assert cols["document_pages"]["maths_lines"]["nullable"]
    command.downgrade(_config(url), "4395aaeaa186")               # reversible
    eng = create_engine(url)
    assert "reader" not in {c["name"] for c in inspect(eng).get_columns("exams")}
    assert "maths_lines" not in {c["name"] for c in inspect(eng).get_columns("document_pages")}
    eng.dispose()
