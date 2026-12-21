"""The built frontend is served last: unknown /api paths stay 404 JSON, other GET paths fall back to index.html."""
from fastapi.testclient import TestClient

from karma_web import spa
from karma_web.api import create_app
from karma_web.config import Settings


def test_spa_fallback_and_api_404(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>karma</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("1", encoding="utf-8")
    monkeypatch.setattr(spa, "DIST", dist)
    c = TestClient(create_app(Settings(app_dir=tmp_path / "app", database_url="", job_mode="off")))
    r = c.get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "karma" in r.text
    assert c.get("/exams/3").status_code == 200
    assert c.get("/assets/app.js").headers["content-type"].startswith("text/javascript")
    assert c.get("/api/nope").status_code == 404
    assert c.get("/api").status_code == 404
    assert c.post("/nope").status_code == 405
    assert c.get("/api/health").status_code == 200
