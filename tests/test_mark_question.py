"""POST /api/mark-question with the real markers and stand-in models. No model files are needed."""
import base64
import io
import struct
from dataclasses import replace
from fractions import Fraction

import numpy as np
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


def test_suggested_marks_are_kept_apart_from_marks(client, models):  # noqa: F811
    models["texteller"] = Model("2+2=4")
    body = question(max_marks=2)
    body["steps"].append({"id": "s2", "description": "double", "marks": 1, "kind": "maths_value", "accepted": ["8"]})
    out = post(client, body).json()
    assert (out["route"], out["marks"], out["suggested_marks"]) == ("teacher", None, "1")
    assert [(s["awarded"], s["suggested"]) for s in out["steps"]] == [("0", "1"), ("0", "0")]


def test_no_suggestion_when_nothing_was_right(client, models):  # noqa: F811
    models["texteller"] = Model("2+2=5")
    assert post(client, question()).json()["suggested_marks"] is None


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


def test_photo_that_grows_as_a_png_still_reaches_the_reader(client, models, monkeypatch):  # noqa: F811
    models["texteller"] = Model("2+2=4")
    noise = np.random.default_rng(1).integers(90, 160, (300, 400, 3), dtype=np.uint8)
    out = io.BytesIO()
    Image.fromarray(noise).save(out, "JPEG", quality=60)
    for module in (machine, factory):                   # a limit between the photo's size and its size as a PNG
        monkeypatch.setattr(module, "MAX_IMAGE_BYTES", 2 * len(out.getvalue()))
    photo = base64.b64encode(out.getvalue()).decode("ascii")
    assert len(machine._answer_png(photo, factory.MAX_IMAGE_BYTES)) > factory.MAX_IMAGE_BYTES
    assert post(client, question(answer_image=photo)).json()["marks"] == "1"
    assert models["texteller"].shapes == [(300, 400)]


def test_damaged_photo_metadata_still_turns_the_photo(client, models):  # noqa: F811
    models["texteller"] = Model("2+2=4")
    entry = struct.Struct("<HHI4s")
    exif = (b"Exif\0\0II*\0" + struct.pack("<IH", 8, 2) + entry.pack(0x0103, 7, 4, b"abcd")     # text where a number belongs
            + entry.pack(0x0112, 3, 1, struct.pack("<HH", 6, 0)) + struct.pack("<I", 0))
    assert post(client, question(answer_image=image("JPEG", exif=exif))).status_code == 200
    assert models["texteller"].shapes == [(40, 20)]


def test_image_is_decoded_only_while_holding_the_lock(client, models, monkeypatch):  # noqa: F811
    monkeypatch.setattr(machine, "_answer_png", lambda *a: pytest.fail("decoded while busy"))
    with machine._one_at_a_time:
        assert post(client, question()).status_code == 503


def test_bad_image_is_refused_and_frees_the_lock(client, models):  # noqa: F811
    models["texteller"] = Model("2+2=4")
    assert post(client, question(answer_image="AAAA")).status_code == 422
    assert post(client, question()).status_code == 200


def test_transparent_page_is_white(client):  # noqa: F811
    out = io.BytesIO()
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(out, "PNG")
    png = machine._answer_png(base64.b64encode(out.getvalue()).decode("ascii"), 10_000)
    assert Image.open(io.BytesIO(png)).getpixel((0, 0)) == (255, 255, 255)


def test_sixteen_bit_image_is_refused(client, models):  # noqa: F811
    out = io.BytesIO()
    Image.fromarray(np.full((4, 4), 30000, np.uint16)).save(out, "PNG")
    body = question(answer_image=base64.b64encode(out.getvalue()).decode("ascii"))
    assert post(client, body).status_code == 422


def test_access_is_checked_before_the_body(client):  # noqa: F811
    assert client.post(PATH, json={"not": "valid"}).status_code == 401
    assert client.post(PATH, json={"not": "valid"}, headers=h(client, "scanner")).status_code == 403


def test_marks_are_never_rounded():
    shown = [machine._display_mark(Fraction(m)) for m in ("2", "1/2", "1/3", "1/1000")]
    assert shown == ["2", "0.50", "1/3", "1/1000"]


@pytest.mark.parametrize("fmt", ["GIF", "TIFF", "BMP", "WEBP"])
def test_other_image_types_are_refused(client, models, fmt):  # noqa: F811
    assert post(client, question(answer_image=image(fmt))).status_code == 422


def test_too_many_pixels_are_refused(client, models, monkeypatch):  # noqa: F811
    monkeypatch.setattr(machine, "MAX_IMAGE_PIXELS", 100)
    assert post(client, question()).status_code == 413


def test_image_limit_is_20_mb_even_when_uploads_allow_more(client):  # noqa: F811
    assert machine._image_limit(replace(client.app.state.settings, max_upload_mb=80)) == factory.MAX_IMAGE_BYTES == 20 * 1024 * 1024
