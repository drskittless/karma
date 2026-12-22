"""Real TexTeller run on a synthetic line. Skipped unless KARMA_RUN_MODELS=1 and the model files are present."""
import io
import os
from fractions import Fraction

import pytest

from karma.contracts.marking import MarkRequest, SchemeStep, validate_result
from karma_ml.hwr import recognizers

pytestmark = [
    pytest.mark.skipif(os.environ.get("KARMA_RUN_MODELS") != "1", reason="set KARMA_RUN_MODELS=1 to run real models"),
    pytest.mark.skipif(bool(recognizers.check_files("TexTeller") or recognizers.check_files("hwr/PP-OCRv5_server_det_onnx")),
                       reason="TexTeller or detector model files missing"),
]


def _line_png(text: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 160), "white")
    ImageDraw.Draw(img).text((40, 50), text, fill="black", font=ImageFont.load_default(size=48))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_texteller_marks_a_rendered_line():
    from karma_ml.factory import maths_marker
    step = SchemeStep("s1", "x = 2", Fraction(2), "maths_value", ("2",))
    req = MarkRequest("q1", "maths", "Solve.", Fraction(2), (step,), answer_image=_line_png("x = 2"))
    result = maths_marker().mark(req)
    print(f"\nroute={result.route} marks={result.marks} confidence={result.confidence:.3f} "
          f"model={result.model} reason={result.reason!r} timings_ms={dict(result.timings_ms)}")
    for a in result.steps:
        print(f"  step {a.step_id}: awarded={a.awarded} conf={a.confidence:.3f} box={a.box} evidence={a.evidence!r}")
    validate_result(req, result)
    assert (result.route == "auto" and result.marks == req.max_marks) or (result.route == "teacher" and result.marks is None)
    assert result.model.endswith("+texteller") and "unavailable" not in result.reason, result.reason
    assert "not readable" not in result.reason, result.reason      # at least one line was read and parsed
