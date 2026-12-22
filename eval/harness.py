"""Evaluation runner and CLI: `python -m eval.harness [--final] [--write-thresholds] [--out DIR]`.

Calibration mode reads only calibration-split sets and may write thresholds.json; `--final` reads the frozen
thresholds.json on test-split sets and never writes it. Per-item detail goes to <KARMA_DATA_DIR>/runs/<timestamp>/ only.
Real engines are imported lazily inside the CLI run path (the maths marker only, until other subjects have services).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

from karma import paths
from karma.marking.scheme import SchemeError
from karma.contracts.marking import MarkRequest, MarkingService, validate_result

from . import report
from .groundtruth import (FormatUndefined, GroundTruthError, GtItem, GtSet, blank_count, discover, human_agreement,
                          load_marks_csv, load_regions, load_scheme, load_team_questions, select_main_marks)
from .metrics import Outcome, outcome_from_result, wilson_lower
from .thresholds import load_thresholds, select_thresholds, write_thresholds

REPO = Path(__file__).resolve().parents[1]
THRESHOLDS_PATH = Path(__file__).resolve().parent / "thresholds.json"
Pair = tuple[GtItem, MarkRequest]


@dataclass
class RunResult:
    outcomes: list[Outcome] = field(default_factory=list)
    records: list[dict] = field(default_factory=list)     # per-item detail; written only under KARMA_DATA_DIR/runs
    errors: int = 0
    unmarked: int = 0                                      # items skipped because the human mark was blank
    models: set[tuple[str, str]] = field(default_factory=set)

    @property
    def seconds_per_question(self) -> float | None:
        return sum(r["wall_s"] for r in self.records) / len(self.records) if self.records else None


def _kind(req: MarkRequest) -> str:
    return max(req.steps, key=lambda s: s.marks).kind if req.steps else "exact"      # the step carrying most marks


def run(pairs: list[Pair], service: MarkingService, split: str) -> RunResult:
    """Mark every (ground-truth item, request) with `service`. An exception makes the item ineligible, never a crash."""
    res = RunResult()
    for item, req in pairs:
        if item.mark is None:
            res.unmarked += 1
            continue
        item_id = "/".join(item.key)
        start, error, result = time.perf_counter(), None, None
        try:
            result = service.mark(req)
            validate_result(req, result)
        except Exception as exc:                            # per-item isolation; the type name only (text is untrusted)
            error, res.errors = type(exc).__name__, res.errors + 1
        wall = time.perf_counter() - start
        kind = _kind(req)
        if error is None:
            outcome = outcome_from_result(item_id, req.subject, kind, split, result, item.mark, item.max_marks)
            res.models.add((result.model, result.model_version))
        else:
            outcome = Outcome(item_id, req.subject, kind, split, False, 0.0, None, item.mark, item.max_marks)
        res.outcomes.append(outcome)
        res.records.append({"item_id": item_id, "subject": req.subject, "kind": kind, "split": split,
                            "eligible": outcome.eligible, "confidence": outcome.confidence, "wall_s": wall,
                            "timings_ms": dict(result.timings_ms) if result else {}, "error": error})
    return res


def _threshold_for(thresholds: dict, o: Outcome) -> float | None:
    cell = thresholds.get(o.subject)
    return None if cell is None else cell["kinds"].get(o.kind, cell["threshold"])


def summarise_at(outcomes: list[Outcome], thresholds: dict) -> dict:
    """`metrics.summarise` with a per-subject, per-kind threshold ({subject: {"threshold", "kinds"}})."""
    auto = [o for o in outcomes if o.is_auto(_threshold_for(thresholds, o))]
    correct = sum(o.is_correct() for o in auto)
    total = sum((o.max_marks for o in outcomes), Fraction(0))
    n, n_auto = len(outcomes), len(auto)
    return {"n": n, "n_auto": n_auto, "coverage": n_auto / n if n else 0.0,
            "mark_coverage": float(sum((o.max_marks for o in auto), Fraction(0)) / total) if total else 0.0,
            "accuracy": correct / n_auto if n_auto else None, "wilson_lower": wilson_lower(correct, n_auto),
            "refer_rate": (n - n_auto) / n if n else 0.0}


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


@dataclass
class Evaluation:
    summary: dict
    runs: list[RunResult]
    thresholds: dict | None = None        # calibration only: the full thresholds.json document, ready to write

    @property
    def seconds_per_question(self) -> float | None:
        records = [r for run_ in self.runs for r in run_.records]
        return sum(r["wall_s"] for r in records) / len(records) if records else None


def evaluate(pairs_by_split: dict[str, list[Pair]], service: MarkingService, *, final: bool,
             base_thresholds: dict) -> Evaluation:
    """Calibration (`final=False`) accepts only the calibration split, selects thresholds and builds a calibrated
    document; final accepts only the test split and applies `base_thresholds` unchanged."""
    allowed = "test" if final else "calibration"
    if set(pairs_by_split) - {allowed}:
        raise ValueError(f"{'final' if final else 'calibration'} mode accepts only the {allowed} split")
    runs = [run(pairs, service, split) for split, pairs in pairs_by_split.items()]
    outcomes = [o for r in runs for o in r.outcomes]
    if final:
        return Evaluation(summarise_at(outcomes, base_thresholds["subjects"]), runs)
    chosen = select_thresholds(outcomes, base_thresholds["target"], base_thresholds["min_auto"])
    models = sorted({m for r in runs for m in r.models})
    doc = {**base_thresholds, "status": "calibrated", "subjects": chosen, "n_calibration_items": len(outcomes),
           "model": ",".join(m for m, _ in models), "model_version": ",".join(v for _, v in models)}
    commit = _git_commit()
    if commit:
        doc["git_commit"] = commit
    return Evaluation(summarise_at(outcomes, chosen), runs, doc)


def build_requests(gt_set: GtSet, scheme, items: list[GtItem]) -> list[Pair]:
    """Turn main-marker marks into MarkRequests. Needs the answer-region map, whose format is undefined."""
    load_regions(gt_set.path / "regions.json")             # raises FormatUndefined until the integrator defines it
    raise NotImplementedError("map regions to answer crops and build requests with karma.contracts.from_scheme")


def _gather(sets: list[GtSet], notes: list[str]) -> tuple[list[Pair], int, tuple[int, int] | None]:
    pairs: list[Pair] = []
    blank, agree, n_pairs = 0, 0, 0
    for gt_set in sets:
        if gt_set.writers is not None:
            load_team_questions(gt_set.path / "questions.json")      # raises FormatUndefined
        items = load_marks_csv(gt_set.path / "marks.csv")
        scheme = load_scheme(gt_set.path / "scheme.json")
        blank += blank_count(items)
        if (pair := human_agreement(items)):
            agree, n_pairs = agree + pair[0], n_pairs + pair[1]
        chosen, main_notes = select_main_marks(items)
        notes += main_notes
        pairs += build_requests(gt_set, scheme, chosen)
    return pairs, blank, (agree, n_pairs) if n_pairs else None


def _default_service() -> MarkingService:
    from karma.automark import MathsMarker                    # lazy: heavy imports only on the real run path
    from karma_ml.factory import TexTellerReader
    return MathsMarker(reader=TexTellerReader(), threshold=0.0)


def _write(out: Path, rows: list[report.MetricRow], evaluation: Evaluation | None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(report.to_markdown(rows), encoding="utf-8")
    if evaluation:
        with open(out / "items.jsonl", "w", encoding="utf-8", newline="\n") as handle:
            for r in evaluation.runs:
                handle.writelines(json.dumps(rec, sort_keys=True) + "\n" for rec in r.records)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m eval.harness", description=__doc__.splitlines()[0])
    ap.add_argument("--final", action="store_true", help="evaluate the test split with the frozen thresholds.json")
    ap.add_argument("--write-thresholds", action="store_true", help="calibration only: write eval/thresholds.json")
    ap.add_argument("--out", help="report folder (default <KARMA_DATA_DIR>/runs/<timestamp>); must be outside the repo")
    ap.add_argument("--thresholds", default=str(THRESHOLDS_PATH), help="thresholds.json to read/write")
    ap.add_argument("--cpu-rupees-per-hour", type=float, help="enables the cost estimate")
    ap.add_argument("--questions-per-booklet", type=int, help="assumption for the cost estimate")
    args = ap.parse_args(argv)
    if args.final and args.write_thresholds:
        print("error: --final never writes thresholds", file=sys.stderr)
        return 2
    data = paths.data_dir()
    out = Path(args.out).resolve() if args.out else data / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if out == REPO or REPO in out.parents:
        print("error: --out must be outside the repository", file=sys.stderr)
        return 2
    try:
        base = load_thresholds(args.thresholds)
    except (OSError, ValueError) as exc:
        print(f"error: cannot read thresholds: {exc}", file=sys.stderr)
        return 2
    if args.final and base["status"] != "calibrated":
        print("error: thresholds.json is uncalibrated; run calibration with --write-thresholds first", file=sys.stderr)
        return 2
    sets, notes = discover(data / "groundtruth", "final" if args.final else "calibration")
    reason, evaluation, kw = "; ".join([report.NOT_READY, *notes]), None, {}
    if sets:
        gather_notes: list[str] = []
        try:
            pairs, blank, agreement = _gather(sets, gather_notes)
            kw = {"n_unmarked": blank, "agreement": agreement}
            split = "test" if args.final else "calibration"
            evaluation = evaluate({split: pairs}, _default_service(), final=args.final, base_thresholds=base)
        except FormatUndefined as exc:
            reason = "; ".join([f"skipped: {exc}", *gather_notes])
        except (GroundTruthError, SchemeError, OSError, ValueError) as exc:
            print(f"error: ground truth unusable: {exc}", file=sys.stderr)
            return 1
    for note in gather_notes if sets else []:
        print(f"note: {note}", file=sys.stderr)
    if evaluation:
        kw.update(n_errors=sum(r.errors for r in evaluation.runs),
                  seconds_per_question=evaluation.seconds_per_question,
                  cpu_rupees_per_hour=args.cpu_rupees_per_hour, questions_per_booklet=args.questions_per_booklet)
    rows = report.build_report(evaluation.summary if evaluation else None, reason=reason, **kw)
    _write(out, rows, evaluation)
    if args.write_thresholds:
        if evaluation and evaluation.thresholds:
            write_thresholds(args.thresholds, evaluation.thresholds)
        else:
            print("note: no evaluation ran, so thresholds.json was not written", file=sys.stderr)
    print(report.to_markdown(rows))
    print(f"report folder: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
