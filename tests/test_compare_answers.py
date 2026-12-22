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
    monkeypatch.setattr(compare_answers, "ROOT", tmp_path.resolve())
    (tmp_path / "answers.json").write_text("[]")
    monkeypatch.setattr("sys.argv", ["compare_answers.py", str(tmp_path)])
    assert compare_answers.main() == 2 and "outside the repository" in capsys.readouterr().out
