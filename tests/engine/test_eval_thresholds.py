import dataclasses
import hashlib
import json
from fractions import Fraction as F
from pathlib import Path

import pytest

from eval.metrics import Outcome, cer, outcome_from_result, summarise, wilson_lower
from eval.thresholds import load_thresholds, script_split, select_threshold, select_thresholds, write_thresholds
from karma.automark import MathsMarker
from karma.contracts.marking import MarkRequest, SchemeStep, validate_result

ROOT = Path(__file__).resolve().parents[2]


def out(i, conf, correct=True, split="calibration", subject="maths", kind="maths_value", eligible=True, max_marks=2):
    ai = F(max_marks) if correct else F(0)
    return Outcome(f"i{i}", subject, kind, split, eligible, conf, ai if eligible else None, F(max_marks), F(max_marks))


def block(conf, n, wrong=0, start=0, **kw):
    return [out(start + i, conf, correct=i >= wrong, **kw) for i in range(n)]


def test_selects_lowest_qualifying_threshold():
    # 0.90: 10 items with 4 wrong; 0.95: 15 right; 0.99: 10 right.
    items = block(0.90, 10, wrong=4) + block(0.95, 15, start=100) + block(0.99, 10, start=200)
    assert select_threshold(items, target=0.95, min_auto=20) == 0.95
    assert select_threshold(items, target=0.95, min_auto=25) == 0.95 and select_threshold(items, 0.95, 26) is None
    assert select_threshold(items, target=0.6, min_auto=20) == 0.90      # 31/35 at 0.90 is 0.886 >= 0.6


def test_returns_none_when_too_few_or_never_accurate():
    assert select_threshold(block(0.99, 19)) is None
    assert select_threshold(block(0.99, 30, wrong=10)) is None
    assert select_threshold([]) is None
    assert select_threshold(block(0.99, 30, eligible=False)) is None


def test_ties_move_together_and_ineligible_ignored():
    items = block(0.9, 10) + block(0.9, 10, wrong=10, start=50) + block(0.99, 20, start=100) \
        + block(0.5, 40, wrong=40, start=200, eligible=False)
    assert select_threshold(items) == 0.99          # the 0.9 tie group drops accuracy to 30/40


def test_rejects_non_calibration_outcomes():
    with pytest.raises(ValueError):
        select_threshold(block(0.99, 25) + block(0.99, 5, split="test", start=900))
    with pytest.raises(ValueError):
        select_thresholds(block(0.99, 5, split="test"))


def test_per_subject_and_kind_with_fallback():
    items = (block(0.99, 25, kind="maths_value") + block(0.99, 5, kind="point", start=100)
             + block(0.99, 25, wrong=25, kind="maths_expr", start=200)
             + block(0.97, 30, subject="theory", kind="point", start=300))
    got = select_thresholds(items)
    assert got["theory"] == {"threshold": 0.97, "kinds": {"point": 0.97}}
    # maths overall is 30/55 accurate, so no subject threshold: thin "point" inherits None, maths_expr stays None,
    # while maths_value (25 right items) still qualifies on its own.
    assert got["maths"] == {"threshold": None, "kinds": {"maths_expr": None, "maths_value": 0.99, "point": None}}
    items2 = block(0.99, 30, kind="maths_value") + block(0.99, 5, kind="point", start=100)
    assert select_thresholds(items2)["maths"] == {"threshold": 0.99, "kinds": {"maths_value": 0.99, "point": 0.99}}
    thin = select_thresholds(block(0.99, 5))
    assert thin["maths"] == {"threshold": None, "kinds": {"maths_value": None}}


def test_selection_ignores_test_outcomes_leakage():
    calibration = block(0.90, 12, wrong=5) + block(0.96, 30, start=100) + block(0.99, 8, start=200, kind="point")
    test = block(0.90, 30, split="test", start=500) + block(0.99, 30, split="test", start=600, kind="point")
    pool = calibration + test
    before = select_thresholds([o for o in pool if o.split == "calibration"])
    flipped = [dataclasses.replace(o, confidence=1.0 - o.confidence, ai_marks=F(0), human_marks=F(2))
               if o.split == "test" else o for o in pool]
    after = select_thresholds([o for o in flipped if o.split == "calibration"])
    assert before == after and before["maths"]["threshold"] == 0.96
    with pytest.raises(ValueError):
        select_thresholds(flipped)


def test_script_split_pins_the_k26_formula():
    # Pinned by hand: sha256("<package>/<script>")[:8] / 2**32 is 0.4243, 0.8148 and 0.1562 for these; below 0.4 is calibration.
    assert script_split("maths-30-2-1", "S01") == "test"
    assert script_split("maths-30-2-1", "S02") == "test"
    assert script_split("maths-30-2-1", "S03") == "calibration"
    for package, script in [("maths-30-2-1", "S01"), ("sci-1", "A"), ("a", "b"), ("p", "S99"), ("p", "S100")]:
        share = int(hashlib.sha256(f"{package}/{script}".encode()).hexdigest()[:8], 16) / 2**32
        assert script_split(package, script) == ("calibration" if share < 0.4 else "test")


def test_script_split_depends_on_package_and_roughly_follows_the_share():
    splits = [script_split("maths-1", f"S{i:03d}") for i in range(400)]
    assert 0.3 < splits.count("calibration") / 400 < 0.5 and set(splits) == {"calibration", "test"}
    assert script_split("a", "S1") == script_split("a", "S1")
    assert {script_split(f"pkg{i}", "S01") for i in range(20)} == {"calibration", "test"}


def test_wilson_and_cer_values():
    assert wilson_lower(0, 0) == 0.0 and wilson_lower(0, 10) == pytest.approx(0.0, abs=1e-12)
    assert wilson_lower(20, 20) == pytest.approx(0.8389, abs=1e-3)
    assert wilson_lower(5, 10) == pytest.approx(0.2366, abs=1e-3)
    with pytest.raises(ValueError):
        wilson_lower(3, 2)
    assert cer("", "") == 0.0 and cer("", "a") == 1.0 and cer("abc", "abc") == 0.0
    assert cer("kitten", "sitting") == pytest.approx(3 / 6) and cer("abcd", "") == 1.0


def test_summarise_hand_computed():
    items = [out(1, 0.99, max_marks=2), out(2, 0.97, correct=False, max_marks=4),
             out(3, 0.80, max_marks=2), out(4, 0.99, eligible=False, max_marks=2)]
    s = summarise(items, 0.95)
    assert (s["n"], s["n_auto"]) == (4, 2) and s["coverage"] == 0.5 and s["refer_rate"] == 0.5
    assert s["mark_coverage"] == 0.6 and s["accuracy"] == 0.5 and s["wilson_lower"] == wilson_lower(1, 2)
    never = summarise(items, None)
    assert never["n_auto"] == 0 and never["accuracy"] is None and never["refer_rate"] == 1.0
    assert summarise(items, 0.0)["n_auto"] == 3 and summarise([], 0.5)["coverage"] == 0.0


def test_outcome_validation():
    with pytest.raises(TypeError):
        Outcome("i", "maths", "point", "test", True, 0.9, 1.0, F(1), F(1))
    with pytest.raises(ValueError):
        Outcome("i", "maths", "point", "dev", False, 0.9, None, F(1), F(1))


def _request(answer, max_marks=2):
    steps = (SchemeStep("S1", "value", F(max_marks), "maths_value", accepted=("2",)),)
    return MarkRequest("Q1", "maths", "Solve", F(max_marks), steps, answer_text=answer)


@pytest.mark.parametrize("text_conf", [0.95, 0.99, 1.0])
@pytest.mark.parametrize("answer", ["x = 2", "x = 3", "x = 1\nx = 2"])
def test_threshold_sweep_matches_real_marker(text_conf, answer):
    req = _request(answer)
    base = MathsMarker(threshold=0.0, text_confidence=text_conf).mark(req)
    validate_result(req, base)
    oc = outcome_from_result("q", "maths", "maths_value", "calibration", base, F(2), F(2))
    for t in (0.0, 0.5, 0.95, 0.96, 0.99, 1.0):
        res = MathsMarker(threshold=t, text_confidence=text_conf).mark(req)
        should_auto = base.route == "auto" and base.confidence >= t
        assert (res.route == "auto") == should_auto == oc.is_auto(t)
        assert res.confidence == base.confidence
        if should_auto:
            assert res.marks == base.marks


def test_outcome_from_result_eligibility():
    good = MathsMarker(threshold=0.0).mark(_request("x = 2"))
    refer = MathsMarker(threshold=0.0).mark(_request("x = 3"))
    assert outcome_from_result("a", "maths", "k", "test", good, F(2), F(2)).eligible
    o = outcome_from_result("b", "maths", "k", "test", refer, F(0), F(2))
    assert not o.eligible and o.ai_marks is None


def test_write_and_load_thresholds_deterministic(tmp_path):
    data = {"version": 1, "status": "calibrated", "subjects": {"b": {"threshold": 0.9}, "a": None}}
    write_thresholds(tmp_path / "a.json", data)
    write_thresholds(tmp_path / "b.json", dict(reversed(list(data.items()))))
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()
    assert load_thresholds(tmp_path / "a.json") == data
    (tmp_path / "bad.json").write_text('{"version": 2}')
    with pytest.raises(ValueError):
        load_thresholds(tmp_path / "bad.json")


def test_shipped_thresholds_file_is_uncalibrated():
    data = load_thresholds(ROOT / "eval" / "thresholds.json")
    assert data["status"] == "uncalibrated" and data["subjects"] == {} and data["tolerance"] == "K5"
    assert "calibration_sets" not in data and "sha256(package/script)" in data["split_rule"] and json.loads(json.dumps(data)) == data


def test_exact_marks_show_what_the_tolerance_hides():
    def item(i, ai, human, eligible=True):
        return Outcome(f"e{i}", "maths", "maths_value", "test", eligible, 0.99, F(ai) if eligible else None, F(human), F(2))
    got = summarise([item(1, "2", "2"), item(2, "2", "3/2"), item(3, "2", "0"), item(4, "1", "3/2"), item(5, 0, 2, False)], 0.9)
    assert got["accuracy"] == 3 / 4 and (got["same"], got["more"], got["less"]) == (1, 2, 1)
    assert got["mean_difference"] == 0.75 and summarise([], 0.9)["mean_difference"] is None
