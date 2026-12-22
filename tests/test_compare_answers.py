"""scripts/compare_answers.py with a stand-in service and made-up answers."""
import json
from fractions import Fraction

import pytest

from karma.automark import MathsMarker
from scripts import compare_answers


class Typed:
    """Marks the image bytes as if they were typed text."""

    def mark(self, req):
        from dataclasses import replace
        return MathsMarker().mark(replace(req, answer_image=None, answer_text=req.answer_image.decode()))


def entry(name, expected, accepted="5"):
    return {"image": name, "kind": "maths_value", "accepted": [accepted], "marks": "1", "expected": expected}


def test_counts_right_wrong_and_teacher(tmp_path):
    for name, text in (("a", "x = 5"), ("b", "x = 5"), ("c", "x = 6")):
        (tmp_path / name).write_text(text)
    (tmp_path / "answers.json").write_text(json.dumps([entry("a", "1"), entry("b", "0"), entry("c", "0")]))
    lines = []
    assert compare_answers.compare(tmp_path, Typed, lines.append) == {"right": 1, "wrong": 1, "teacher": 1}
    assert lines[-1].startswith("\n3 answers: 1 marked, same") and "x = 5" not in "".join(lines)


def test_several_steps_and_exact_marks(tmp_path):
    (tmp_path / "a").write_text("x = 5\n5 + 7 = 12")
    steps = [{"kind": "maths_value", "accepted": [v], "marks": "1/2"} for v in ("5", "12")]
    assert compare_answers.to_request({"image": "a", "steps": steps, "expected": "1"}, tmp_path.resolve()).max_marks == Fraction(1)


def test_an_image_outside_the_folder_is_refused(tmp_path):
    with pytest.raises(ValueError, match="outside"):
        compare_answers.to_request(entry("../secret.png", "1"), tmp_path.resolve())


def test_a_folder_inside_the_repository_is_refused(monkeypatch, capsys, tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "answers.json").write_text("[]")
    monkeypatch.setattr("sys.argv", ["compare_answers.py", str(tmp_path)])
    assert compare_answers.main() == 2 and "outside any git repository" in capsys.readouterr().out


@pytest.mark.parametrize("bad, message", [({"accepted": "15"}, "must be a list"), ({"expected": "5"}, "not between"),
                                          ({"expected": "-1"}, "not between")])
def test_mistakes_in_answers_json_stop_the_run(tmp_path, bad, message):
    (tmp_path / "a").write_text("x = 5")
    (tmp_path / "answers.json").write_text(json.dumps([entry("a", "1") | bad]))
    with pytest.raises(ValueError, match=message):
        compare_answers.compare(tmp_path, Typed, lambda line: None)


def test_photos_are_prepared_like_the_endpoint_does(tmp_path, monkeypatch, capsys):
    """A photo taken with the phone on its side reaches the service upright."""
    import io

    from PIL import Image

    from karma_web import marking_service
    seen = []

    class Service(Typed):
        def __init__(self, settings):
            pass

        def mark(self, req):
            seen.append(Image.open(io.BytesIO(req.answer_image)).size)
            return MathsMarker().mark(req)

    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (40, 20), "white").save(tmp_path / "a.jpg", exif=exif)
    (tmp_path / "answers.json").write_text(json.dumps([entry("a.jpg", "1")]))
    monkeypatch.setattr(marking_service, "QuestionService", Service)
    monkeypatch.setattr("sys.argv", ["compare_answers.py", str(tmp_path)])
    monkeypatch.setattr("sys.stdout.reconfigure", lambda **kw: None, raising=False)
    assert compare_answers.main() == 0 and seen == [(20, 40)]
