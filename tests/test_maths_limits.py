"""Nested powers must be referred quickly, never evaluated; model folders may hold only manifest-listed files."""
import time

import pytest

from karma.scoring import maths
from karma.scoring.maths import Status, verify_step


@pytest.mark.parametrize("n", [3, 5, 7, 8, 12])
def test_nested_powers_are_referred_quickly(n):
    line = "(" * n + "10" + "".join(")^12" for _ in range(n))
    t = time.perf_counter()
    assert verify_step(line, "1").status is Status.REFER
    assert time.perf_counter() - t < 1
    with pytest.raises(maths.Unsupported):
        maths.parse(line)


@pytest.mark.parametrize("line", ["(x^2)^3", "10^12^12", "((x+1)^12+1)^12", "(10^12)^12", "999999999999999^12", "(1/999999999999999)^-12"])
def test_big_or_stacked_powers_are_unsupported(line):
    t = time.perf_counter()
    with pytest.raises(maths.Unsupported):
        maths.parse(line)
    assert time.perf_counter() - t < 1


def test_huge_value_reason_never_formats_a_giant_int():
    assert maths._show(10 ** 5000) == "<very large number>"
    assert len(maths._show(sum(10 ** i for i in range(100)))) <= 60


@pytest.mark.parametrize("line, result, status", [
    ("x^2", "x^2", Status.EVIDENCED), ("2^10 = 1024", "1024", Status.EVIDENCED),
    ("(3/2)^2 = 9/4", "9/4", Status.EVIDENCED), ("10^12", "1000000000000", Status.EVIDENCED),
    ("(1/2)^-3 = 8", "8", Status.EVIDENCED), ("2^10 = 1000", "1024", Status.NOT_EVIDENCED),
])
def test_ordinary_powers_still_work(line, result, status):
    assert verify_step(line, result).status is status


def test_model_folder_with_unlisted_file_is_refused(tmp_path, monkeypatch):
    from karma_ml.hwr import recognizers as r
    (tmp_path / "TexTeller").mkdir()
    (tmp_path / "TexTeller" / "config.json").write_text("{}")
    (tmp_path / "MANIFEST.tsv").write_text("path\tlicence\tsha256\tbytes\turl\nTexTeller/config.json\tMIT\tab\t2\tu\n")
    monkeypatch.setattr(r, "MODELS_ROOT", tmp_path)
    monkeypatch.setattr(r, "MANIFEST", tmp_path / "MANIFEST.tsv")
    r.refuse_unlisted_files("TexTeller")                       # listed only: fine
    (tmp_path / "TexTeller" / "sub").mkdir()
    (tmp_path / "TexTeller" / "sub" / "evil.py").write_text("x")
    with pytest.raises(r.ModelFilesInvalid, match="not listed"):
        r.refuse_unlisted_files("TexTeller")
