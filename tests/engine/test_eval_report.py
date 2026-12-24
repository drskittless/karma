from eval.metrics import summarise
from eval.report import MetricRow, NOT_READY, PackageRow, build_report, limits_markdown, package_markdown, to_markdown
import pytest


def by_name(rows):
    return {r.name: r for r in rows}


def summary(n=100, n_auto=60, accuracy=0.97, mark_coverage=0.5):
    return {"n": n, "n_auto": n_auto, "coverage": n_auto / n, "mark_coverage": mark_coverage, "accuracy": accuracy,
            "wilson_lower": 0.9, "refer_rate": 1 - n_auto / n, "same": n_auto - min(n_auto, 3), "more": min(n_auto, 3),
            "less": 0, "mean_difference": 0.05 if n_auto else None}


def test_no_data_skips_every_real_metric_with_reason():
    rows = build_report(None)
    assert all(r.status == "skipped" and r.value is None for r in rows)
    assert all(NOT_READY in r.note for r in rows if r.name in ("Coverage (items)", "Accuracy (auto items)", "Refer rate"))


def test_statuses_measured_failed_skipped():
    rows = by_name(build_report(summary(), agreement=(9, 10), seconds_per_question=2.0))
    acc = rows["Accuracy (auto items)"]
    assert acc.status == "measured" and "n=60" in acc.note and "Wilson lower bound 0.900" in acc.note
    assert by_name(build_report(summary(accuracy=0.94)))["Accuracy (auto items)"].status == "failed"
    assert rows["Human agreement (double-marked)"].value == 0.9
    assert rows["Seconds per question"].status == "measured"
    assert by_name(build_report(summary()))["Human agreement (double-marked)"].status == "skipped"
    assert by_name(build_report(summary(n_auto=0, accuracy=None)))["Accuracy (auto items)"].status == "skipped"
    assert by_name(build_report(summary(), cer_value=0.1))["CER (handwriting)"].status == "measured"
    assert rows["CER (handwriting)"].status == "skipped"


def test_teacher_minutes_always_skipped():
    assert by_name(build_report(summary(), agreement=(1, 1), seconds_per_question=1.0))["Teacher minutes"].status == "skipped"


def test_cost_needs_the_rate_and_is_labelled_an_estimate():
    base = build_report(summary(mark_coverage=0.5), seconds_per_question=36.0)
    assert by_name(base)["Cost per booklet (Rs)"].status == "skipped"
    rows = by_name(build_report(summary(mark_coverage=0.5), seconds_per_question=36.0, cpu_rupees_per_hour=10,
                                questions_per_booklet=30))
    cost = rows["Cost per booklet (Rs)"]
    assert cost.value == pytest.approx(25.74 + 30 * 36 * 10 / 3600 + 0.5 * 111)    # compute Rs 3
    assert cost.note.startswith("ESTIMATE") and "Rs 10/h" in cost.note and "30 questions" in cost.note


def test_markdown_is_aggregate_only_and_escapes_pipes():
    md = to_markdown(build_report(summary()) + [MetricRow("x|y", 0.5, "measured", "a|b\nc")])
    assert md.splitlines()[0] == "| Metric | Value | Status | Note |" and "x/y" in md and "a/b c" in md
    assert "item_id" not in md and "Q1" not in md


def test_status_is_validated():
    with pytest.raises(ValueError):
        MetricRow("x", 1.0, "great")
    assert summarise([], 0.5)["n"] == 0


def test_package_table_counts_and_says_plainly_when_a_side_is_empty():
    rows = [PackageRow("maths-1", "maths", "calibration", 3, 5, 2, {"no region for the answer": 1, "x|y": 2}, 4, (3, 4)),
            PackageRow("sci-1", "theory", "calibration", 0, None, None, {}, 0)]
    md = package_markdown(rows)
    assert "| maths-1 | maths | calibration | 3 | 5 | 2 | 3 | 4 | 3 of 4 within K5 |" in md
    assert "1 skipped: no region for the answer; 2 skipped: x/y" in md
    assert "| sci-1 | theory | calibration | 0 | - | - | 0 | 0 | no marks_second.csv pairs | no calibration scripts: this side is empty, so there is no threshold and no result |" in md
    assert to_markdown(build_report(None), rows).count("| Package |") == 1 and "| Package |" not in to_markdown(build_report(None))


def test_blank_and_skipped_counts_and_cer_reason_are_reported():
    got = by_name(build_report(summary(), n_blank=4, n_skipped=7, cer_reason="no reader"))
    assert "4 blank answers and 7 skipped items not evaluated" in got["Refer rate"].note
    assert got["CER (handwriting)"].note == "no reader" and got["CER (handwriting)"].status == "skipped"


def test_exact_marks_are_reported_beside_the_tolerance():
    rows = by_name(build_report(summary()))
    assert rows["More marks than the teacher"].value == 3 / 60 and rows["More marks than the teacher"].note.startswith("3 of 60")
    assert rows["Same marks as the teacher"].value == 57 / 60 and rows["Average difference in marks"].value == 0.05
    none = by_name(build_report(summary(n_auto=0, accuracy=None)))
    assert none["More marks than the teacher"].status == none["Average difference in marks"].status == "skipped"


def test_limits_table_is_in_order_and_only_there_when_measured():
    md = limits_markdown({0.99: summary(n_auto=0, accuracy=None), 0.9: summary()})
    assert md.splitlines()[2:] == ["| 90% | 60 | 57 | 3 | 0 | 40 |", "| 99% | 0 | 0 | 0 | 0 | 100 |"]
    assert "| Limit |" in to_markdown([], None, {0.9: summary()}) and "| Limit |" not in to_markdown([])
