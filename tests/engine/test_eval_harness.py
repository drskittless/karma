import builtins
import json
from fractions import Fraction as F
from pathlib import Path

import pytest

from eval import harness
from eval.groundtruth import GtItem
from eval.thresholds import load_thresholds
from karma.contracts.marking import MarkRequest, MarkResult, SchemeStep, StepAward

ROOT = Path(__file__).resolve().parents[2]
SCHEME = {"set_id": "cbse-30-2-1-W1", "version": "v1", "tick": "1",
          "questions": [{"id": "Q1", "options": [{"id": "A", "steps": [{"id": "A1", "ticks": 2}]}]}]}
CSV = "set_id,question_id,part,max_marks,marker,mark,step_marks_json,page,notes\nS,Q1,a,2,m1,2,,1,\n"


def pair(i, mark=F(2)):
    item = GtItem("S", f"Q{i}", "a", F(2), "m1", mark, None, "1", "")
    return item, MarkRequest(f"Q{i}", "maths", "q", F(2), (SchemeStep("A1", "d", F(2), "maths_value"),))


class Service:
    """Scripted fake: confidence by question number; Q3 raises; Q4 returns a teacher route."""
    def mark(self, req):
        n = int(req.question_id[1:])
        if n == 3:
            raise RuntimeError("boom with student text")
        if n == 4:
            return MarkResult(req.question_id, "teacher", None, req.max_marks, 0.2,
                              (StepAward("A1", F(0), "", 0.2),), "refer", "fake", "1", 0.0, {"total": 5})
        return MarkResult(req.question_id, "auto", F(2), req.max_marks, 0.9,
                          (StepAward("A1", F(2), "ev", 0.9),), "ok", "fake", "1", 0.0, {"total": 7})


def test_run_collects_outcomes_timings_and_isolates_errors():
    res = harness.run([pair(1), pair(2), pair(3), pair(4), pair(5, mark=None)], Service(), "calibration")
    assert [o.eligible for o in res.outcomes] == [True, True, False, False]
    assert res.errors == 1 and res.unmarked == 1 and res.models == {("fake", "1")}
    assert all(r["wall_s"] >= 0 for r in res.records) and res.records[0]["timings_ms"] == {"total": 7}
    assert res.records[2]["error"] == "RuntimeError" and "boom" not in json.dumps(res.records)
    assert res.seconds_per_question is not None


def test_contract_violation_counts_as_error():
    class Bad:
        def mark(self, req):
            return MarkResult("other", "auto", F(2), req.max_marks, 0.9, (), "x", "m", "1", 0.0, {})
    assert harness.run([pair(1)], Bad(), "calibration").errors == 1


def test_evaluate_calibration_selects_and_final_applies_frozen_thresholds():
    base = load_thresholds(ROOT / "eval" / "thresholds.json") | {"min_auto": 2}
    cal = harness.evaluate({"calibration": [pair(1), pair(2), pair(4)]}, Service(), final=False, base_thresholds=base)
    assert cal.thresholds["status"] == "calibrated" and cal.thresholds["model"] == "fake"
    assert cal.thresholds["subjects"]["maths"]["threshold"] == 0.9 and cal.summary["n_auto"] == 2
    final = harness.evaluate({"test": [pair(1), pair(4)]}, Service(), final=True, base_thresholds=cal.thresholds)
    assert final.thresholds is None and final.summary["n_auto"] == 1 and final.summary["accuracy"] == 1.0
    with pytest.raises(ValueError):
        harness.evaluate({"test": [pair(1)]}, Service(), final=False, base_thresholds=base)
    with pytest.raises(ValueError):
        harness.evaluate({"calibration": [pair(1)]}, Service(), final=True, base_thresholds=cal.thresholds)


def test_cli_without_ground_truth_skips_everything_and_exits_zero(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    out = tmp_path / "out"
    assert harness.main(["--out", str(out)]) == 0
    text = (out / "report.md").read_text(encoding="utf-8")
    assert "GT-1/GT-2 not ready" in text and "measured" not in text.split("\n", 2)[2] and "failed" not in text
    assert not (out / "items.jsonl").exists() and "Teacher minutes" in capsys.readouterr().out


def test_cli_default_output_goes_under_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path))
    assert harness.main([]) == 0
    assert list((tmp_path / "runs").glob("*/report.md"))


def test_cli_refuses_output_inside_repo(tmp_path, monkeypatch):
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path))
    assert harness.main(["--out", str(ROOT / "eval" / "_runs")]) == 2
    assert not (ROOT / "eval" / "_runs").exists()


def test_final_with_uncalibrated_thresholds_errors_and_never_writes(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path))
    th = tmp_path / "t.json"
    th.write_text((ROOT / "eval" / "thresholds.json").read_text(encoding="utf-8"), encoding="utf-8")
    before = th.read_bytes()
    assert harness.main(["--final", "--thresholds", str(th), "--out", str(tmp_path / "o")]) == 2
    assert "uncalibrated" in capsys.readouterr().err
    assert harness.main(["--final", "--write-thresholds", "--thresholds", str(th)]) == 2
    assert th.read_bytes() == before


def test_calibration_never_opens_test_split_paths(tmp_path, monkeypatch):
    gt = tmp_path / "groundtruth"
    for name in ("cbse-30-2-1-W1", "cbse-30-2-1-W2", "cbse-30-2-1-W3"):
        (gt / name).mkdir(parents=True)
        (gt / name / "marks.csv").write_text(CSV, encoding="utf-8")
        (gt / name / "scheme.json").write_text(json.dumps(SCHEME), encoding="utf-8")
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path))
    opened = []
    real_open, real_path_open = builtins.open, Path.open
    monkeypatch.setattr(builtins, "open", lambda f, *a, **k: (opened.append(str(f)), real_open(f, *a, **k))[1])
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: (opened.append(str(self)), real_path_open(self, *a, **k))[1])
    assert harness.main(["--out", str(tmp_path / "o"), "--thresholds", str(ROOT / "eval" / "thresholds.json")]) == 0
    assert any("W1" in p and p.endswith("marks.csv") for p in opened)
    assert not [p for p in opened if "W2" in p or "W3" in p]
    assert "regions.json format is undefined" in (tmp_path / "o" / "report.md").read_text(encoding="utf-8")
    opened.clear()
    th = tmp_path / "final.json"
    th.write_text(json.dumps({**json.loads((ROOT / "eval" / "thresholds.json").read_text(encoding="utf-8")),
                              "status": "calibrated"}), encoding="utf-8")
    assert harness.main(["--final", "--thresholds", str(th), "--out", str(tmp_path / "o2")]) == 0
    assert not [p for p in opened if "W1" in p]
