"""Answer Sheet Tester, stage 1: made-up pages and fake models only."""
import io
import threading
import time

import pytest
from PIL import Image

from karma.access import Role
from karma_web import auth, pdfs
from karma_web.api import create_app
from karma_web.config import Settings
from karma_web.db import make_engine, make_sessionmaker
from karma_web.sheet_tester import Found, ModelProblem
from tests.test_web_api import Client, PW, h

API = "/api/sheet-tester"


def app_for(tmp_path, on=True):
    st = Settings(app_dir=tmp_path, database_url="", render_dpi=72, session_hours=1, max_upload_mb=1, hwr_model="",
                  job_mode="off", allowed_origins=("http://localhost:5173",), sheet_tester=on)
    app = create_app(st)
    with make_sessionmaker(make_engine(st.db_url))() as s:
        for name, role in (("admin", Role.ADMIN), ("teacher", Role.TEACHER), ("teacher2", Role.TEACHER),
                           ("scanner", Role.SCANNER)):
            auth.create_user(s, name, PW, role)
        s.commit()
    return Client(app)


class Fake:
    """Finds the dark block on the page, then one piece of evidence in each answer."""
    def __init__(self):
        self.missing, self.bad, self.loaded, self.seen = {}, {}, [], []
        self.gate, self.started = threading.Event(), threading.Event()
        self.gate.set()

    def problem(self, kind):
        return self.missing.get(kind, "")

    def load(self, kind):
        if kind in self.bad or kind in self.missing:
            raise ModelProblem(self.bad.get(kind) or self.missing[kind])
        self.loaded.append(kind)
        return self

    def find(self, rgb, regions=None):
        self.started.set()
        assert self.gate.wait(10)
        self.seen.append(rgb.shape)
        if regions is not None:
            return [Found((r[0], r[1], r[0] + 5, r[1] + 5), 0.4, i) for i, r in enumerate(regions)]
        ys, xs = (rgb[..., 0] < 100).nonzero()
        return [Found((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1), 0.8)] if len(xs) else []


@pytest.fixture
def client(tmp_path):
    c = app_for(tmp_path)
    c.fake = c.app.state.sheet_tester.models = Fake()
    yield c
    c.fake.gate.set()


def sheet(pages=1, fmt="PNG", size=(200, 400), **kw):
    ims = [Image.new("RGB", size, "white") for _ in range(pages)]
    for im in ims:
        im.paste("black", (20, 40, 60, 60))                 # x 0.1-0.3, y 0.1-0.15 of the page
    out = io.BytesIO()
    more = {"save_all": True, "append_images": ims[1:], "resolution": 150} if fmt == "PDF" else {}
    ims[0].save(out, fmt, **more, **kw)
    return out.getvalue()


def upload(c, who, data=None, name="a.png"):
    return c.post(f"{API}/sheet", files={"file": (name, data or sheet())}, headers=who)


def finish(c, who):
    for _ in range(500):
        s = c.get(API, headers=who).json()
        if not s["busy"]:
            return s
        time.sleep(0.01)
    raise AssertionError("the job did not finish")


def test_off_by_default_and_the_app_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.delenv("KARMA_SHEET_TESTER", raising=False)
    assert Settings().sheet_tester is False
    (tmp_path / "sheet_tester").mkdir()
    c = app_for(tmp_path, on=False)
    assert c.get(API, headers=h(c, "teacher")).status_code == 404
    assert "sheet_tester" not in c.get("/api/health").json()["capabilities"]
    assert not (tmp_path / "sheet_tester").exists()          # leftovers go even when the setting is turned off


def test_setting_accepts_only_on_or_off(monkeypatch):
    monkeypatch.setenv("KARMA_SHEET_TESTER", "yes")
    with pytest.raises(ValueError, match="KARMA_SHEET_TESTER"):
        Settings()


def test_teachers_and_admins_only(client):
    assert client.get(API).status_code == 401
    scanner = h(client, "scanner")
    assert upload(client, scanner).status_code == 403
    calls = [("get", ""), ("get", "/pages/1/image"), ("post", "/run"), ("post", "/cancel"), ("delete", "")]
    assert {client.request(m, API + p, headers=scanner).status_code for m, p in calls} == {403}
    assert client.post(f"{API}/pages/1/turn", json={"degrees": 90}, headers=scanner).status_code == 403
    assert client.get(API, headers=h(client, "admin")).status_code == 200


def test_boxes_are_found_one_model_at_a_time_and_carry_no_marks(client):
    t = h(client, "teacher")
    assert len(upload(client, t, sheet(2, "PDF"), "a.pdf").json()["sheet"]["pages"]) == 2
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)["sheet"]
    assert (s["status"], s["done"], s["total"], client.fake.loaded) == ("done", 4, 4, ["region", "evidence"])
    a, e = s["pages"][1]["boxes"]
    assert a["box"] == pytest.approx([0.1, 0.1, 0.2, 0.05], abs=0.02) and a["confidence"] == 0.8
    assert (e["kind"], e["answer"], e["confidence"]) == ("evidence", a["id"], 0.4)
    assert "mark" not in str(s).lower() and "score" not in str(s).lower()


def test_a_sheet_belongs_to_the_person_who_uploaded_it(client):
    t, other = h(client, "teacher"), h(client, "teacher2")
    upload(client, t)
    assert client.get(API, headers=other).json()["sheet"] is None
    assert client.get(f"{API}/pages/1/image", headers=other).status_code == 404


def test_turning_a_page_drops_its_boxes_and_new_boxes_fit_the_turned_page(client):
    t = h(client, "teacher")
    upload(client, t)
    client.post(f"{API}/run", headers=t)
    finish(client, t)
    page = client.post(f"{API}/pages/1/turn", json={"degrees": 90}, headers=t).json()["sheet"]["pages"][0]
    assert (page["revision"], page["checked"], page["boxes"]) == (2, False, [])
    img = Image.open(io.BytesIO(client.get(f"{API}/pages/1/image", headers=t).content))
    assert img.size == (400, 200)
    client.post(f"{API}/run", headers=t)
    a = finish(client, t)["sheet"]["pages"][0]["boxes"][0]
    assert a["box"] == pytest.approx([0.85, 0.1, 0.05, 0.2])  # clockwise: the top edge is now on the right
    assert client.post(f"{API}/pages/1/turn", json={"degrees": 45}, headers=t).status_code == 422


def test_a_phone_photo_is_shown_upright_and_at_page_size(client):
    t, exif = h(client, "teacher"), Image.Exif()
    exif[0x0112] = 6                                          # "turn me 90 degrees clockwise"
    upload(client, t, sheet(fmt="JPEG", size=(4000, 3000), exif=exif), "a.jpg")
    img = Image.open(io.BytesIO(client.get(f"{API}/pages/1/image", headers=t).content))
    assert max(img.size) == 1754 and img.height > img.width


def test_missing_models_are_named_and_the_rest_keeps_working(client):
    t = h(client, "teacher")
    client.fake.missing["evidence"] = "file not found"
    upload(client, t)
    assert client.get(API, headers=t).json()["models"][1] == {"name": "Evidence finder", "problem": "file not found"}
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)["sheet"]
    assert s["status"] == "done" and "Evidence finder" in s["problems"][0]
    assert [b["kind"] for b in s["pages"][0]["boxes"]] == ["answer"] and s["pages"][0]["checked"]
    client.fake.missing["region"] = "file not found"
    r = client.post(f"{API}/run", headers=t)
    assert r.status_code == 422 and "Answer finder" in r.json()["detail"]
    assert client.get(f"{API}/pages/1/image", headers=t).status_code == 200


def test_a_bad_checksum_stops_the_job_with_the_reason(client):
    t = h(client, "teacher")
    client.fake.bad["region"] = "checksum does not match"
    upload(client, t)
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)["sheet"]
    assert (s["status"], s["pages"][0]["boxes"]) == ("failed", []) and "checksum does not match" in s["message"]


def test_until_the_loader_exists_the_page_says_the_models_are_missing(tmp_path):
    c = app_for(tmp_path)
    assert all(m["problem"] for m in c.get(API, headers=h(c, "teacher")).json()["models"])


@pytest.mark.parametrize("data", [b"%PDF-1.7 broken", b"\x89PNG\r\n\x1a\nbroken", sheet()[:200], b"II*\x00tiff"])
def test_damaged_files_are_refused_and_the_old_sheet_stays(client, data):
    t = h(client, "teacher")
    old = upload(client, t).json()["sheet"]["id"]
    assert upload(client, t, data).status_code == 422
    assert client.get(API, headers=t).json()["sheet"]["id"] == old
    assert len(list(client.app.state.sheet_tester.folder.iterdir())) == 1


def test_limits_on_type_size_pages_and_pixels(client, monkeypatch):
    t = h(client, "teacher")
    assert upload(client, t, b"hello").status_code == 415
    assert upload(client, t, sheet() + b"0" * 1024 * 1024).status_code == 413
    monkeypatch.setattr(pdfs, "MAX_PAGES", 2)
    assert "limit is 2" in upload(client, t, sheet(3, "PDF")).json()["detail"]
    monkeypatch.setattr(pdfs, "MAX_IMAGE_PIXELS", 1000)
    assert upload(client, t).status_code == upload(client, t, sheet(1, "PDF")).status_code == 422


def test_cancel_stops_between_pages_and_only_one_job_runs(client):
    t, other = h(client, "teacher"), h(client, "teacher2")
    upload(client, t, sheet(3, "PDF"))
    upload(client, other)
    client.fake.gate.clear()
    client.post(f"{API}/run", headers=t)
    assert client.fake.started.wait(10)
    assert client.post(f"{API}/run", headers=other).status_code == 409
    assert upload(client, t).status_code == 409
    assert client.post(f"{API}/pages/1/turn", json={"degrees": 90}, headers=t).status_code == 409
    assert client.post(f"{API}/cancel", headers=t).json()["sheet"]["status"] == "stopping"
    client.fake.gate.set()
    s = finish(client, t)["sheet"]
    assert s["status"] == "cancelled" and len(client.fake.seen) == 1 and not any(p["checked"] for p in s["pages"])
    client.post(f"{API}/run", headers=t)
    assert finish(client, t)["sheet"]["status"] == "done"


def test_clear_all_deletes_files_and_results_even_during_a_job(client):
    t = h(client, "teacher")
    upload(client, t)
    client.fake.gate.clear()
    client.post(f"{API}/run", headers=t)
    assert client.fake.started.wait(10)
    assert client.delete(API, headers=t).json()["sheet"] is None
    assert list(client.app.state.sheet_tester.folder.iterdir()) == []
    client.fake.gate.set()
    assert finish(client, t)["sheet"] is None
    assert client.get(f"{API}/pages/1/image", headers=t).status_code == 404


def test_an_unexpected_error_does_not_repeat_its_text(client):
    t = h(client, "teacher")
    client.fake.find = lambda *a: 1 / 0
    upload(client, t)
    client.post(f"{API}/run", headers=t)
    s = finish(client, t)["sheet"]
    assert s["status"] == "failed" and "ZeroDivisionError" in s["message"] and "division by" not in s["message"]
