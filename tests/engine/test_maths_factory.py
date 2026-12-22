import io
import subprocess
import sys
from fractions import Fraction

import pytest

from karma.automark import ReaderUnavailable
from karma.contracts.marking import MarkRequest, SchemeStep, validate_result
from karma_ml import factory
from karma_ml.hwr import recognizers


def _png(size=(40, 20)) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, "PNG")
    return buf.getvalue()


def _req(**kw) -> MarkRequest:
    step = SchemeStep("s1", "x = 2", Fraction(2), "maths_value", ("2",))
    return MarkRequest("q1", "maths", "Solve.", Fraction(2), (step,), **kw)


@pytest.fixture
def no_models(tmp_path, monkeypatch):
    monkeypatch.setattr(recognizers, "MODELS_ROOT", tmp_path)
    monkeypatch.setattr(recognizers, "MANIFEST", tmp_path / "MANIFEST.tsv")
    monkeypatch.setattr(recognizers, "_hash_ok", {})


def test_importing_the_factory_loads_no_model_libraries():
    code = ("import sys, karma_ml.factory; "
            "bad = [m for m in ('torch', 'onnxruntime', 'transformers', 'cv2', 'karma_ml.hwr.recognizers') if m in sys.modules]; "
            "sys.exit(1 if bad else 0)")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_missing_models_make_the_reader_unavailable(no_models):
    with pytest.raises(ReaderUnavailable):
        factory.TexTellerReader().read(_png())


def test_missing_models_route_an_image_answer_to_the_teacher(no_models):
    req = _req(answer_image=_png())
    result = factory.maths_marker().mark(req)
    validate_result(req, result)
    assert result.route == "teacher" and result.marks is None


@pytest.mark.parametrize("bad", [b"", b"not an image at all", _png()[:30]])
def test_corrupt_bytes_are_unavailable(bad):
    with pytest.raises(ReaderUnavailable):
        factory.TexTellerReader().read(bad)


def test_oversized_bytes_are_refused(monkeypatch):
    monkeypatch.setattr(factory, "MAX_IMAGE_BYTES", 10)
    with pytest.raises(ReaderUnavailable, match="too large"):
        factory.TexTellerReader().read(_png())


def test_too_many_pixels_are_refused_before_decoding(monkeypatch):
    monkeypatch.setattr(factory, "MAX_IMAGE_PIXELS", 100)
    with pytest.raises(ReaderUnavailable, match="pixels"):
        factory.TexTellerReader().read(_png((40, 20)))


def test_box_is_normalised_and_clamped():
    assert factory.normalise_box((10, 20, 50, 40), 100, 200) == (0.1, 0.1, 0.5, 0.2)
    assert factory.normalise_box((-5, 0, 150, 300), 100, 200) == (0.0, 0.0, 1.0, 1.0)
    assert factory.normalise_box((50, 40, 10, 20), 100, 200) == (0.5, 0.2, 0.5, 0.2)
    assert factory.normalise_box(None, 100, 200) is None
    assert factory.normalise_box((0, 0, 1, 1), 0, 10) is None
