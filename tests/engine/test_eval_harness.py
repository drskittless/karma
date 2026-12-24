import builtins
import io
import json
from fractions import Fraction as F
from pathlib import Path

import pytest
from PIL import Image

from eval import harness
from eval.groundtruth import GroundTruthError, GtItem, discover
from eval.thresholds import load_thresholds
from gt_helpers import REGION, SCHEME, make_package  # noqa: F401  (fixture)
from karma.contracts.marking import MarkRequest, MarkResult, SchemeStep, StepAward

ROOT = Path(__file__).resolve().parents[2]
THRESHOLDS = ROOT / "eval" / "thresholds.json"


def pair(i, mark=F(2)):
    item = GtItem("p", "S", f"Q{i}", "", F(2), mark, None, "1", "")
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


class AutoAll:
    """Marks every request in full with confidence 0.9 and remembers what it was asked."""
    def __init__(self):
        self.seen = []

    def mark(self, req):
        self.seen.append(req)
        return MarkResult(req.question_id, "auto", req.max_marks, req.max_marks, 0.9,
                          tuple(StepAward(s.id, s.marks, "ev", 0.9) for s in req.steps), "ok", "fake", "1", 0.0, {"total": 1})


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
    base = load_thresholds(THRESHOLDS) | {"min_auto": 2}
    cal = harness.evaluate({"calibration": [pair(1), pair(2), pair(4)]}, Service(), final=False, base_thresholds=base)
    assert cal.thresholds["status"] == "calibrated" and cal.thresholds["model"] == "fake"
    assert cal.thresholds["subjects"]["maths"]["threshold"] == 0.9 and cal.summary["n_auto"] == 2
    final = harness.evaluate({"test": [pair(1), pair(4)]}, Service(), final=True, base_thresholds=cal.thresholds)
    assert final.thresholds is None and final.summary["n_auto"] == 1 and final.summary["accuracy"] == 1.0
    with pytest.raises(ValueError):
        harness.evaluate({"test": [pair(1)]}, Service(), final=False, base_thresholds=base)
    with pytest.raises(ValueError):
        harness.evaluate({"calibration": [pair(1)]}, Service(), final=True, base_thresholds=cal.thresholds)


def package_of(pkg, split):
    packages, _ = discover(pkg.path.parents[1], "calibration" if split == "calibration" else "final")
    return next(p for p in packages if p.code == pkg.path.name)


def gather(pkg, split="calibration", supported=frozenset({"maths"})):
    return harness.gather_package(package_of(pkg, split), split, supported)


def image_size(png):
    with Image.open(io.BytesIO(png)) as im:
        return im.size


def test_gather_builds_requests_from_the_scheme_and_the_cropped_answer(make_package):
    pkg = make_package(cal=1, test=1)
    got = gather(pkg)
    (item, req), = got.pairs
    assert (item.script, item.question_id) == (pkg.cal[0], "Q1") and got.scripts == 1 and got.rows == 1
    assert req.subject == "maths" and req.max_marks == F(2) and req.question_text == "Find x" and req.option_id == "A"
    assert req.steps[0].kind == "maths_value" and req.steps[0].accepted == ("4",) and req.or_group is None
    w, h = image_size(req.answer_image)
    assert abs(w - 120) <= 1 and abs(h - 90) <= 1          # 0.8 x 0.4 of a 150 x 225 pixel page (150 dpi)
    assert not got.skipped and got.blank == 0


def test_several_boxes_are_stacked_in_reading_order(make_package):
    boxes = [{"page": 1, "box": [0, 0, 1, 0.2]}, {"page": 2, "box": [0, 0.5, 0.5, 1]}]
    pkg = make_package(regions={"{cal}": {"Q1": boxes}})
    (_, req), = gather(pkg).pairs
    w, h = image_size(req.answer_image)
    assert abs(w - 150) <= 1 and abs(h - (45 + 113)) <= 2
    with Image.open(io.BytesIO(req.answer_image)) as im:       # page 1 is white and page 2 is grey: white on top
        assert im.getpixel((5, 5)) == (255, 255, 255) and im.getpixel((5, h - 5)) != (255, 255, 255)


def test_empty_mark_is_skipped_and_a_missing_region_is_never_a_zero(make_package):
    pkg = make_package(rows=["{cal},Q1,,2,,,1,unreadable", "{cal},Q2,A,2,1,,1,", "{cal},Q1,A,2,2,,1,"],
                       regions={"{cal}": {"Q1": [REGION]}})
    got = gather(pkg)
    assert [i.part for i, _ in got.pairs] == ["A"] and got.pairs[0][0].mark == F(2)
    assert got.skipped == {"no agreed mark (empty mark)": 1, "no region for the answer": 1}


def test_blank_answers_are_counted_and_not_evaluated(make_package):
    pkg = make_package(rows=["{cal},Q1,,2,0,,1,blank", "{cal},Q2,A,2,0,,1,wrong"], regions={"{cal}": {"Q2": [REGION]}})
    got = gather(pkg)
    assert got.blank == 1 and got.rows == 2 and [i.question_id for i, _ in got.pairs] == ["Q2"]
    assert got.pairs[0][0].mark == F(0)            # a teacher's real 0 with a region is still evaluated, not dropped
    assert not got.skipped


def test_adapter_errors_skip_the_item_with_a_reason(make_package):
    pkg = make_package(rows=["{cal},Q3,,1,1,,1,", "{cal},Q9,,1,1,,1,", "{cal},Q2,,2,2,,1,", "{cal},Q1,Z,2,2,,1,"],
                       regions={"{cal}": {q: [REGION] for q in ("Q3", "Q9", "Q2", "Q1")}})
    got = gather(pkg)
    assert got.pairs == [] and sum(got.skipped.values()) == 4
    assert any("ambiguous" in r for r in got.skipped) and any(r.startswith("KeyError") for r in got.skipped)
    assert any("select one scheme option" in r for r in got.skipped)


def test_or_part_becomes_the_option_id_and_an_or_group(make_package):
    pkg = make_package(rows=["{cal},Q2,B,2,2,,1,"], regions={"{cal}": {"Q2": [REGION]}})
    (_, req), = gather(pkg).pairs
    assert req.option_id == "B" and req.or_group == "Q2" and req.steps[0].id == "B1"


def test_theory_items_are_skipped_until_a_marker_is_wired(make_package):
    pkg = make_package("sci-t", "theory")
    got = gather(pkg)
    assert got.pairs == [] and got.skipped == {harness.THEORY_SKIP: 1} and got.subject == "theory"
    assert len(gather(pkg, supported=frozenset({"maths", "theory"})).pairs) == 1


def test_script_pdf_problems_skip_only_that_script(make_package):
    pkg = make_package(cal=2, rows=["{cal},Q1,,2,2,,1,", "{cal1},Q1,,2,2,,1,"],
                       regions={"{cal}": {"Q1": [REGION]}, "{cal1}": {"Q1": [REGION]}})
    (pkg.path / "scripts" / f"{pkg.cal[0]}.pdf").write_bytes(b"not a pdf")
    got = gather(pkg)
    assert [i.script for i, _ in got.pairs] == [pkg.cal[1]] and list(got.skipped.values()) == [1]
    assert next(iter(got.skipped)).startswith("script PDF unusable")
    far = gather(make_package("far", regions={"{cal}": {"Q1": [{"page": 9, "box": [0, 0, 1, 1]}]}}))
    assert far.pairs == [] and "beyond the end" in next(iter(far.skipped))


def test_pixel_limit_skips_the_item(make_package, monkeypatch):
    monkeypatch.setattr("karma_ml.factory.MAX_IMAGE_PIXELS", 100)
    got = gather(make_package())
    assert got.pairs == [] and "too many pixels" in next(iter(got.skipped))


def test_calibration_never_reads_test_scripts_and_the_scheme_is_never_written_back(make_package, monkeypatch):
    bad_test_row = "{test},Q1,,2,999,,1,"                       # invalid on purpose: a calibration run must not parse it
    pkg = make_package(cal=1, test=1, rows=["{cal},Q1,,2,2,,1,", bad_test_row], second=["{cal},Q1,,2,2,,1,", bad_test_row],
                       regions={"{cal}": {"Q1": [REGION]}, "{test}": {"Q1": {"page": 0}}})
    scheme_before = (pkg.path / "scheme.json").read_bytes()
    package = package_of(pkg, "calibration")
    opened = []
    real_open, real_read = builtins.open, Path.read_bytes
    monkeypatch.setattr(builtins, "open", lambda f, *a, **k: (opened.append(str(f)), real_open(f, *a, **k))[1])
    monkeypatch.setattr(Path, "read_bytes", lambda self: (opened.append(str(self)), real_read(self))[1])
    got = harness.gather_package(package, "calibration")
    monkeypatch.undo()
    assert len(got.pairs) == 1 and got.agreement == (1, 1)
    assert [p for p in opened if p.endswith(".pdf")] == [str(pkg.path / "scripts" / f"{pkg.cal[0]}.pdf")]
    assert (pkg.path / "scheme.json").read_bytes() == scheme_before
    with pytest.raises(GroundTruthError):                       # the test side does hold the invalid row
        gather(pkg, "test")


def test_empty_side_opens_nothing_and_says_so(make_package, monkeypatch):
    pkg = make_package(cal=1, test=0)
    package = package_of(pkg, "test")
    monkeypatch.setattr(Path, "read_bytes", lambda self: pytest.fail("opened a file"))
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: pytest.fail("opened a file"))
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: pytest.fail("opened a file"))
    got = harness.gather_package(package, "test")
    assert got.pairs == [] and got.scripts == 0 and got.rows == 0


def test_a_scheme_that_cannot_be_activated_is_an_error_not_a_skip(make_package):
    broken = json.loads(json.dumps(SCHEME))
    broken["questions"][0]["options"][0]["steps"][0]["ticks"] = 0
    with pytest.raises(GroundTruthError, match="cannot be activated"):
        gather(make_package(scheme=broken))


def test_agreement_comes_only_from_marks_second_csv(make_package):
    pkg = make_package(rows=["{cal},Q1,,2,2,,1,"], second=["{cal},Q1,,2,0,,1,"])
    assert gather(pkg).agreement == (0, 1)
    assert gather(make_package("other")).agreement is None


def test_cer_ignores_unclear_spans_and_needs_a_reader():
    from eval.metrics import cer_distance
    assert cer_distance("abc", "abc") == (0, 3) and cer_distance("abc", "abd") == (1, 3)
    assert cer_distance("a[?]c", "aXXXc") == (0, 2) and cer_distance("a[?]c", "ac") == (0, 2)
    assert cer_distance("a[?]c", "bc") == (1, 2) and cer_distance("[?]", "anything") == (0, 0)
    texts = {("S01", "Q1"): "hello", ("S01", "Q2"): "wo[?]d"}
    assert harness.measure_cer(texts, lambda s, q: "hallo" if q == "Q1" else "world") == pytest.approx(1 / 8)
    assert harness.measure_cer({("S01", "Q1"): "[?]"}, lambda s, q: "x") is None and harness.measure_cer({}, None) is None


def test_default_service_is_the_maths_marker_without_loading_a_model():
    from karma.automark.service import QuestionMarker
    service, supported = harness._default_service()
    assert isinstance(service, QuestionMarker) and supported == {"maths"}


def run_cli(tmp_path, monkeypatch, *args, service=None):
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(harness, "_default_service", lambda *_: (service or AutoAll(), frozenset({"maths"})))
    return harness.main(list(args))


def test_cli_without_ground_truth_skips_everything_and_exits_zero(tmp_path, monkeypatch, capsys):
    (tmp_path / "data").mkdir()
    monkeypatch.setenv("KARMA_DATA_DIR", str(tmp_path / "data"))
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
    th.write_text(THRESHOLDS.read_text(encoding="utf-8"), encoding="utf-8")
    before = th.read_bytes()
    assert harness.main(["--final", "--thresholds", str(th), "--out", str(tmp_path / "o")]) == 2
    assert "uncalibrated" in capsys.readouterr().err
    assert harness.main(["--final", "--write-thresholds", "--thresholds", str(th)]) == 2
    assert th.read_bytes() == before


def test_cli_calibration_end_to_end_then_final_on_the_test_side(make_package, tmp_path, monkeypatch):
    pkg = make_package(cal=1, test=1, rows=["{cal},Q1,,2,2,,1,", "{cal},Q2,A,2,1,,1,", "{cal},Q3,,1,0,,1,blank", "{test},Q1,,2,2,,1,"],
                       regions={"{cal}": {"Q1": [REGION]}, "{test}": {"Q1": [REGION]}})
    th = tmp_path / "th.json"
    th.write_text(json.dumps({**json.loads(THRESHOLDS.read_text(encoding="utf-8")), "min_auto": 1}), encoding="utf-8")
    service = AutoAll()
    assert run_cli(tmp_path, monkeypatch, "--thresholds", str(th), "--write-thresholds", "--out", str(tmp_path / "o1"),
                   service=service) == 0
    assert {r.question_id for r in service.seen} == {"Q1"}            # only the calibration script's one markable answer
    report = (tmp_path / "o1" / "report.md").read_text(encoding="utf-8")
    assert "| maths-t | maths | calibration | 1 | 1 | 0 | 1 | 1 |" in report and "no region for the answer" in report
    assert json.loads(th.read_text(encoding="utf-8"))["status"] == "calibrated"
    assert "Coverage (items)" in report and "CER (handwriting)" in report and "no handwriting text reader" in report
    assert pkg.test[0] not in (tmp_path / "o1" / "items.jsonl").read_text(encoding="utf-8")
    final_service = AutoAll()
    assert run_cli(tmp_path, monkeypatch, "--final", "--thresholds", str(th), "--out", str(tmp_path / "o2"),
                   service=final_service) == 0
    assert len(final_service.seen) == 1             # no limits are compared on the test side
    assert "| 90% | 1 | 1 | 0 | 0 | 0 |" in report and "| Limit |" not in (tmp_path / "o2" / "report.md").read_text(encoding="utf-8")
    assert "| maths-t | maths | test | 1 | 1 | 0 | 0 | 0 |" in (tmp_path / "o2" / "report.md").read_text(encoding="utf-8")


def test_cli_says_plainly_when_a_side_is_empty(make_package, tmp_path, monkeypatch):
    make_package(cal=2, test=0)
    th = tmp_path / "th.json"
    th.write_text(THRESHOLDS.read_text(encoding="utf-8").replace('"uncalibrated"', '"calibrated"'), encoding="utf-8")
    service = AutoAll()
    assert run_cli(tmp_path, monkeypatch, "--final", "--thresholds", str(th), "--out", str(tmp_path / "o"),
                   service=service) == 0
    text = (tmp_path / "o" / "report.md").read_text(encoding="utf-8")
    assert service.seen == [] and "the test side is empty: no threshold and no result" in text
    assert "no test scripts: this side is empty" in text and "measured" not in text.split("| Package")[0].split("\n", 2)[2]
    assert not (tmp_path / "o" / "items.jsonl").exists()


def test_cli_reports_an_unusable_package_and_exits_one(make_package, tmp_path, monkeypatch, capsys):
    make_package(rows=["{cal},Q1,,2,9,,1,"])
    assert run_cli(tmp_path, monkeypatch, "--thresholds", str(THRESHOLDS), "--out", str(tmp_path / "o")) == 1
    assert "row 2" in capsys.readouterr().err


class Lines:
    """A reader with made-up lines, `(text, confidence)` by image; counts how often it reads."""
    name = "made-up"

    def __init__(self, lines):
        self.lines, self.reads = lines, 0

    def read(self, image):
        from karma.automark import LineReading
        self.reads += 1
        return [LineReading(text, conf, conf, None, False) for text, conf in self.lines[image]]


def answer(i, image, mark):
    item, req = pair(i, F(mark))
    step = SchemeStep("A1", "Value of x", F(2), "maths_value", ("18",))
    return item, harness.dataclasses.replace(req, steps=(step,), answer_image=image)


def test_limits_mark_again_without_reading_again():
    """Q1 is right and faint. Q2 is right, then a faint line nobody can check. Q3 is wrong, misread as right at 94%."""
    lines = Lines({b"1": [("x = 18", 0.93)], b"2": [("x = 18", 0.999), ("???", 0.93)], b"3": [("x = 18", 0.94)]})
    reader = harness._ReadOnce(lines)
    pairs = [answer(1, b"1", 2), answer(2, b"2", 2), answer(3, b"3", 0)]
    got = harness.at_limits(pairs, lambda limit: harness._default_service(reader, limit)[0], "calibration")
    assert lines.reads == 3 and tuple(got) == harness.LIMITS
    assert (got[0.92]["same"], got[0.92]["more"]) == (2, 1)            # the misreading costs a wrong full mark
    assert (got[0.95]["n_auto"], got[0.99]["n_auto"]) == (0, 0)        # Q2's own line is sure; the faint one refers it
    with pytest.raises(ValueError, match="calibration"):
        harness.at_limits(pairs, None, "test")
