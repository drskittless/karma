"""POST /api/mark-question with the real markers and stand-in models. No model files are needed."""
import base64
import io
from dataclasses import replace

import pytest
from PIL import Image

from karma_ml import factory
from karma_ml.hwr.recognizers import Reading
from karma_web import reading
from karma_web.routers import machine
from tests.test_web_api import client, h, settings  # noqa: F401  (fixtures)

PATH = "/api/mark-question"


class Model:
    def __init__(self, *texts, conf=0.999):
        self.texts, self.conf, self.shapes = texts, conf, []

    def read(self, bgr):
        self.shapes.append(bgr.shape[:2])
        return [Reading(t, self.conf, (0, 0, 10, 10), None) for t in self.texts]


@pytest.fixture
def models(monkeypatch):
    held = {}
    monkeypatch.setattr(reading, "_models", held)
    return held


def image(fmt="PNG", size=(40, 20), **kw):
    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, fmt, **kw)
    return base64.b64encode(out.getvalue()).decode("ascii")


def question(kind="maths_value", accepted=("4",), **kw):
    return {"question_id": "Q1", "subject": "maths", "question_text": "2 + 2?", "max_marks": 1, "answer_image": image(),
            "steps": [{"id": "s1", "description": "answer", "marks": 1, "kind": kind, "accepted": list(accepted)}], **kw}


def post(client, body):  # noqa: F811
    return client.post(PATH, json=body, headers=h(client, "teacher"))


def test_maths_answer_is_marked_with_the_model_reading_py_holds(client, models):  # noqa: F811
    models["texteller"] = Model(r"2+2=4")
    body = post(client, question()).json()
    assert (body["route"], body["marks"], body["provisional"]) == ("auto", "1", True)
    assert body["lines_read"] == [{"text": "2+2=4", "confidence": 0.999}]


def test_wrong_maths_answer_goes_to_the_teacher_without_marks(client, models):  # noqa: F811
    models["texteller"] = Model("2+2=5")
    body = post(client, question()).json()
    assert (body["route"], body["marks"]) == ("teacher", None) and body["lines_read"][0]["text"] == "2+2=5"


def test_multiple_choice_uses_the_text_reader(client, models):  # noqa: F811
    client.app.state.settings = replace(client.app.state.settings, hwr_model="ppocr")
    models["ppocr"] = Model("(B)", conf=0.8)
    assert post(client, question("mcq", ("B",))).json()["marks"] == "1"
    assert post(client, question("mcq", ("C",))).json()["marks"] is None


def test_typed_answer_needs_no_model(client, models):  # noqa: F811
    assert post(client, question(answer_image=None, answer_text="2+2=4")).json()["marks"] == "1"


def test_missing_model_is_503_and_never_a_made_up_result(client, models, monkeypatch, caplog):  # noqa: F811
    def missing(name):
        raise reading.ReadingUnavailable("C:/private/models/weights.bin is missing")

    monkeypatch.setattr(reading, "_model", missing)
    response = post(client, question())
    assert response.status_code == 503
    assert "private" not in response.text and "private" not in caplog.text


def test_reader_switched_off_is_503(client, models):  # noqa: F811
    client.app.state.settings = replace(client.app.state.settings, maths_model="")
    assert post(client, question()).status_code == 503


def test_only_one_answer_is_marked_at_a_time(client, models):  # noqa: F811
    models["texteller"] = Model("2+2=4")
    with machine._one_at_a_time:
        assert post(client, question()).status_code == 503
    assert post(client, question()).status_code == 200


def test_reader_crash_goes_to_the_teacher_and_frees_the_lock(client, models, caplog):  # noqa: F811
    class Broken:
        def read(self, bgr):
            raise RuntimeError("secret answer text")

    models["texteller"] = Broken()
    for _ in range(2):
        response = post(client, question())
        assert response.status_code == 200 and response.json()["route"] == "teacher"
        assert "secret" not in response.text and "secret" not in caplog.text


def test_phone_jpeg_is_turned_upright(client, models):  # noqa: F811
    models["texteller"] = Model("2+2=4")
    exif = Image.Exif()
    exif[0x0112] = 6                                    # taken with the phone on its side
    assert post(client, question(answer_image=image("JPEG", (40, 20), exif=exif))).status_code == 200
    assert models["texteller"].shapes == [(40, 20)]     # height, width after turning


@pytest.mark.parametrize("fmt", ["GIF", "TIFF", "BMP", "WEBP"])
def test_other_image_types_are_refused(client, models, fmt):  # noqa: F811
    assert post(client, question(answer_image=image(fmt))).status_code == 422


def test_too_many_pixels_are_refused(client, models, monkeypatch):  # noqa: F811
    monkeypatch.setattr(machine, "MAX_IMAGE_PIXELS", 100)
    assert post(client, question()).status_code == 413


def test_image_limit_is_20_mb_even_when_uploads_allow_more(client):  # noqa: F811
    assert machine._image_limit(replace(client.app.state.settings, max_upload_mb=80)) == factory.MAX_IMAGE_BYTES == 20 * 1024 * 1024
