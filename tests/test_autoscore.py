"""Machine draft scoring + teacher snippet review (synthetic data, stub reader). The stub's lines are test data."""
from __future__ import annotations

from karma_web import demo, processing
from karma_ml.hwr.recognizers import Reading
from tests.test_web_api import H, client, settings, setup_exam  # noqa: F401


class _Stub:
    """Reads question numbers and two working lines on the first page it sees only (rotation-invariant key)."""
    name = "stub"

    def __init__(self):
        self.order: list[int] = []

    def read(self, img):
        key = int((img < 150).sum())
        if key not in self.order:
            self.order.append(key)
        if self.order.index(key) != 0:
            return []
        h = img.shape[0]
        y = lambda f: int(h * f)                                       # noqa: E731
        return [Reading("21. AP working", 0.95, (10, y(0.05), 300, y(0.08))),
                Reading("22) linear equations", 0.95, (10, y(0.50), 300, y(0.53))),
                Reading("x = 2", 0.95, (10, y(0.60), 300, y(0.63))),
                Reading("y = 7", 0.95, (10, y(0.70), 300, y(0.73)))]


def _exam_with_checkable_q22(client, H):
    e, _ = setup_exam(client, H, signed=False)
    doc = demo.scheme_doc("v-auto")
    q22 = next(q for q in doc["questions"] if q["id"] == "Q22")
    q22["options"][0]["steps"][0]["check_result"] = "2"           # S1 checkable; S2 ("9") will not be found
    q22["options"][0]["steps"][1]["check_result"] = "9"
    sc = client.post(f"/api/exams/{e['id']}/schemes", json={"version": "v-auto", "doc": doc}, headers=H["admin"]).json()
    assert client.post(f"/api/schemes/{sc['id']}/activate", headers=H["admin"]).status_code == 200
    return e


def test_scanner_bulk_gets_random_ids_and_teacher_reviews_only_doubtful_steps(client, H, monkeypatch):
    stub = _Stub()
    monkeypatch.setattr(processing, "_model", lambda st: (stub, ""))
    e = _exam_with_checkable_q22(client, H)
    # AI off: scored nothing, snippet review refused, manual marking unaffected
    r = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": ""},
                    files={"file": ("s1.pdf", demo.booklet_pdf("S1"))}, headers=H["scanner"])
    assert r.status_code == 200 and r.json()["booklet_id"].startswith("BK-")
    assert client.get(f"/api/booklets/{r.json()['id']}/machine-review", headers=H["teacher"]).status_code == 409

    client.post(f"/api/exams/{e['id']}/ai", json={"enabled": True, "authorisation_ref": "BOARD-AUTH-1", "confirm": True},
                headers=H["admin"])
    stub.order.clear()
    b = client.post(f"/api/exams/{e['id']}/booklets", data={"booklet_id": ""},
                    files={"file": ("s2.pdf", demo.booklet_pdf("S2", seed=3))}, headers=H["scanner"]).json()
    assert b["booklet_id"].startswith("BK-") and b["booklet_id"] != r.json()["booklet_id"]
    bid = b["id"]
    url = f"/api/booklets/{bid}/machine-review"
    assert client.get(url, headers=H["scanner"]).status_code == 403              # scanners never see scores
    mr = client.get(url, headers=H["teacher"]).json()
    by = {(i["question_id"], i["step_id"]): i for i in mr["items"]}
    assert by[("Q22", "S1")]["suggestion"] == "award" and not by[("Q22", "S1")]["needs_teacher"]
    assert by[("Q22", "S2")]["suggestion"] == "no_award" and by[("Q22", "S2")]["needs_teacher"]   # never silent zero
    assert all(i["needs_teacher"] for i in mr["items"] if i["question_id"] == "Q21")             # OR question
    assert by[("Q22", "S1")]["view_sha"] and by[("Q22", "S1")]["box"][1] > 0.4                   # snippet location
    assert mr["counts"] == {"needs_teacher": len(mr["items"]) - 1, "confident_open": 1, "decided": 0}

    # stricter cut-off: the same step goes to the teacher
    assert client.put(f"/api/exams/{e['id']}/review-threshold", json={"threshold": 0.99},
                      headers=H["teacher"]).status_code == 403
    client.put(f"/api/exams/{e['id']}/review-threshold", json={"threshold": 0.99}, headers=H["admin"])
    mr = client.post(f"/api/booklets/{bid}/auto-score", headers=H["teacher"]).json()
    assert mr["counts"]["confident_open"] == 0
    client.put(f"/api/exams/{e['id']}/review-threshold", json={"threshold": 0.9}, headers=H["admin"])
    client.post(f"/api/booklets/{bid}/auto-score", headers=H["teacher"])

    # not sent by the scanner yet → teacher cannot decide
    assert client.post(f"/api/booklets/{bid}/approve-confident", headers=H["teacher"]).status_code == 409
    client.post(f"/api/booklets/{bid}/pages/3/blank", headers=H["scanner"])
    assert client.post(f"/api/booklets/{bid}/release", headers=H["scanner"]).status_code == 200

    assert client.post(f"/api/booklets/{bid}/approve-confident", headers=H["admin"]).status_code == 403
    mr = client.post(f"/api/booklets/{bid}/approve-confident", headers=H["teacher"]).json()
    assert mr["counts"]["confident_open"] == 0 and mr["counts"]["decided"] == 1
    # teacher decides the doubtful ones (overriding the machine on S2)
    for i in mr["items"]:
        if i["status"] == "open" and i["option_id"] == "A":
            dec = "award"
            r2 = client.post(f"/api/machine-scores/{i['id']}/decide", json={"decision": dec}, headers=H["teacher"])
            assert r2.status_code == 200, r2.text
    w = client.get(f"/api/booklets/{bid}/workspace", headers=H["teacher"]).json()
    assert {m["examiner"] for m in w["marks"]} == {"teacher"}                  # every mark is the teacher's
    res = client.get(f"/api/booklets/{bid}/result", headers=H["teacher"]).json()
    assert res["unresolved"] == [] and res["total"] == res["max_total"]
    r3 = client.post(f"/api/booklets/{bid}/signoff", json={"scheme_fingerprint": res["scheme_fingerprint"],
                                                          "questions": res["questions"]}, headers=H["teacher"])
    assert r3.status_code == 200                                               # teacher still finalises
    actions = [a["action"] for a in client.get("/api/audit?limit=3000", headers=H["admin"]).json()["entries"]]
    for a in ("machine_scored", "region_from_machine_location", "machine_score_decided", "review_threshold_set"):
        assert a in actions
