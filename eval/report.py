"""Aggregate-only metric rows and Markdown. No per-item or student data ever enters a report."""
from __future__ import annotations

from dataclasses import dataclass

NOT_READY = "GT-1/GT-2 not ready"          # no ground-truth packages found
ACCURACY_TARGET = 0.95                    # docs/product/00_PROJECT_OVERVIEW.md section 4 accuracy bar (K5)
VENDOR_RUPEES, TEACHER_RUPEES = 25.74, 111.0   # docs/product/00_PROJECT_OVERVIEW.md section 3 cost formula
STATUSES = ("measured", "failed", "skipped")


@dataclass(frozen=True)
class MetricRow:
    name: str
    value: float | str | None
    status: str
    note: str = ""

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")


@dataclass(frozen=True)
class PackageRow:
    """One package: counts only. `auto` and `teacher` are None when nothing was run for it."""
    package: str
    subject: str
    split: str
    scripts: int
    auto: int | None
    teacher: int | None
    skipped: dict[str, int]
    blank: int
    agreement: tuple[int, int] | None = None


def _skip(name: str, why: str) -> MetricRow:
    return MetricRow(name, None, "skipped", why)


def build_report(summary: dict | None, *, reason: str = NOT_READY, n_blank: int = 0, n_skipped: int = 0, n_errors: int = 0,
                 agreement: tuple[int, int] | None = None, seconds_per_question: float | None = None,
                 cpu_rupees_per_hour: float | None = None, questions_per_booklet: int | None = None,
                 cer_value: float | None = None, cer_reason: str = "GT-2 transcriptions not available") -> list[MetricRow]:
    """Rows for every metric. `summary` is `metrics.summarise` output (or None); `reason` explains a skipped run."""
    s = summary
    have = s is not None and s["n"] > 0
    why = reason if not have else ""
    rows = [
        MetricRow("Coverage (items)", s["coverage"], "measured", f"{s['n_auto']} of {s['n']} items auto-marked")
        if have else _skip("Coverage (items)", why),
        MetricRow("Mark coverage", s["mark_coverage"], "measured", "share of marks set automatically")
        if have else _skip("Mark coverage", why),
    ]
    if have and s["accuracy"] is not None:
        note = f"within K5 on auto items; n={s['n_auto']}; Wilson lower bound {s['wilson_lower']:.3f}; target {ACCURACY_TARGET}"
        rows.append(MetricRow("Accuracy (auto items)", s["accuracy"],
                              "failed" if s["accuracy"] < ACCURACY_TARGET else "measured", note))
    else:
        rows.append(_skip("Accuracy (auto items)", why or "no auto-marked items"))
    extra = (f"; {n_blank} blank answers and {n_skipped} skipped items not evaluated; "
             f"{n_errors} items errored (treated as referred)")
    rows.append(MetricRow("Refer rate", s["refer_rate"], "measured", "share sent to a teacher" + extra)
                if have else _skip("Refer rate", why))
    rows.append(MetricRow("Human agreement (double-marked)", agreement[0] / agreement[1], "measured",
                          f"{agreement[0]} of {agreement[1]} pairs within K5")
                if agreement else _skip("Human agreement (double-marked)", "no marks_second.csv pairs"))
    rows.append(MetricRow("Seconds per question", seconds_per_question, "measured", "wall time per item")
                if seconds_per_question is not None else _skip("Seconds per question", why or "not timed"))
    rows.append(_skip("Teacher minutes", "not measurable by the harness; needs timed teacher sessions"))
    if cpu_rupees_per_hour is None or questions_per_booklet is None:
        rows.append(_skip("Cost per booklet (Rs)", "needs --cpu-rupees-per-hour and --questions-per-booklet"))
    elif have and seconds_per_question is not None:
        compute = cpu_rupees_per_hour * seconds_per_question * questions_per_booklet / 3600
        cost = VENDOR_RUPEES + compute + (1 - s["mark_coverage"]) * TEACHER_RUPEES
        rows.append(MetricRow("Cost per booklet (Rs)", cost, "measured",
                              f"ESTIMATE: {VENDOR_RUPEES} + compute + (1 - mark coverage) x {TEACHER_RUPEES:g} "
                              f"(00_PROJECT_OVERVIEW section 3); compute Rs {compute:.2f} assumes Rs {cpu_rupees_per_hour}/h "
                              f"and {questions_per_booklet} questions per booklet"))
    else:
        rows.append(_skip("Cost per booklet (Rs)", why or "not timed"))
    rows.append(MetricRow("CER (handwriting)", cer_value, "measured", "character error rate")
                if cer_value is not None else _skip("CER (handwriting)", cer_reason))
    return rows


def package_markdown(packages: list[PackageRow]) -> str:
    """Counts per package and subject. Script codes and counts only; never student text."""
    def cell(text: str) -> str:
        return text.replace("|", "/").replace("\n", " ")
    lines = ["| Package | Subject | Split | Scripts | Auto | Teacher | Skipped | Blank | Agreement | Note |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for p in packages:
        note = f"no {p.split} scripts: this side is empty, so there is no threshold and no result" if not p.scripts else \
            "; ".join(f"{n} skipped: {why}" for why, n in sorted(p.skipped.items()))
        agree = f"{p.agreement[0]} of {p.agreement[1]} within K5" if p.agreement else "no marks_second.csv pairs"
        auto = "-" if p.auto is None else str(p.auto)
        teacher = "-" if p.teacher is None else str(p.teacher)
        lines.append(f"| {cell(p.package)} | {p.subject} | {p.split} | {p.scripts} | {auto} | {teacher} | "
                     f"{sum(p.skipped.values())} | {p.blank} | {agree} | {cell(note)} |")
    return "\n".join(lines) + "\n"


def to_markdown(rows: list[MetricRow], packages: list[PackageRow] | None = None) -> str:
    """Table of aggregates (and, when given, per-package counts), safe to paste into docs."""
    def cell(text: str) -> str:
        return text.replace("|", "/").replace("\n", " ")
    lines = ["| Metric | Value | Status | Note |", "|---|---|---|---|"]
    for r in rows:
        value = "-" if r.value is None else f"{r.value:.3f}" if isinstance(r.value, float) else str(r.value)
        lines.append(f"| {cell(r.name)} | {value} | {r.status} | {cell(r.note)} |")
    text = "\n".join(lines) + "\n"
    return text + ("\n" + package_markdown(packages)) if packages else text
