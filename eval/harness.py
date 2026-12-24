"""Evaluation runner and CLI: `python -m eval.harness [--final] [--write-thresholds] [--out DIR]`.

Reads the K26 ground-truth packages (docs/team/PHASE2_SPLIT.md section 3). Calibration mode reads only the
calibration scripts of each package and may write thresholds.json; `--final` reads the frozen thresholds.json on
the test scripts and never writes it. Per-item detail goes to <KARMA_DATA_DIR>/runs/<timestamp>/ only.
Real engines are imported lazily inside the CLI run path (the maths marker only, until a theory service exists).
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import io
import json
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Callable

from karma import paths
from karma.contracts.marking import MarkRequest, MarkingService, validate_result
from karma.contracts.scheme_adapter import from_scheme
from karma.marking.scheme import Scheme, SchemeError

from . import report
from .groundtruth import (GroundTruthError, GtItem, GtPackage, Region, counts, discover, human_agreement,
                          load_marks_csv, load_regions, load_scheme_doc, load_transcripts)
from .metrics import Outcome, cer_distance, outcome_from_result, summarise, summarise_auto
from .thresholds import load_thresholds, select_thresholds, write_thresholds

RENDER_DPI = 150                       # the app's default viewer resolution (karma_web.config.Settings.render_dpi)
THEORY_SKIP = "theory marker not wired yet (A-4c)"
CER_SKIP = "no handwriting text reader is wired in karma_ml.factory yet (A-4c)"
REPO = Path(__file__).resolve().parents[1]
THRESHOLDS_PATH = Path(__file__).resolve().parent / "thresholds.json"
Pair = tuple[GtItem, MarkRequest]
LIMITS = (0.90, 0.92, 0.95, 0.97, 0.99)      # confidence limits to compare (#60)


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
    return summarise_auto(outcomes, [o for o in outcomes if o.is_auto(_threshold_for(thresholds, o))])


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
    applied: dict = field(default_factory=dict)       # {subject: {"threshold", "kinds"}} used for the summary
    outcomes: list[Outcome] = field(default_factory=list)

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
        return Evaluation(summarise_at(outcomes, base_thresholds["subjects"]), runs, None,
                          base_thresholds["subjects"], outcomes)
    chosen = select_thresholds(outcomes, base_thresholds["target"], base_thresholds["min_auto"])
    models = sorted({m for r in runs for m in r.models})
    doc = {**base_thresholds, "status": "calibrated", "subjects": chosen, "n_calibration_items": len(outcomes),
           "model": ",".join(m for m, _ in models), "model_version": ",".join(v for _, v in models)}
    commit = _git_commit()
    if commit:
        doc["git_commit"] = commit
    return Evaluation(summarise_at(outcomes, chosen), runs, doc, chosen, outcomes)


@dataclass
class Gathered:
    """What one package contributes to a run: requests to mark, and counts of everything that was not marked."""
    package: str
    subject: str
    split: str                                  # "calibration" or "test"
    scripts: int
    pairs: list[Pair] = field(default_factory=list)
    rows: int = 0
    blank: int = 0                              # answers left blank by the student: counted, never evaluated
    skipped: Counter = field(default_factory=Counter)      # reason -> items (never scored 0)
    agreement: tuple[int, int] | None = None


def eval_scheme(scheme: Scheme, doc: dict) -> Scheme:
    """Activate the in-memory draft so `from_scheme` accepts it. For evaluation only: nothing is written back.

    The problems list is the one the app checks before activating (`schemes_io.incomplete`, and at least one question).
    """
    from karma_web import schemes_io
    problems = schemes_io.incomplete(doc) or ([] if doc.get("questions") else ["no questions"])
    scheme.activate("groundtruth-eval", problems)
    return scheme


def crop_answer(pages: list[bytes], regions: list[Region]) -> bytes:
    """Crop each region from its rendered page and stack the crops top to bottom (reading order) into one PNG."""
    from PIL import Image
    from karma_ml.factory import MAX_IMAGE_PIXELS
    crops = []
    for region in regions:
        if region.page > len(pages):
            raise ValueError("region page is beyond the end of the script")
        with Image.open(io.BytesIO(pages[region.page - 1])) as page:
            w, h = page.size
            x0, y0, x1, y1 = region.box
            left, top = min(int(x0 * w), w - 1), min(int(y0 * h), h - 1)
            crops.append(page.convert("RGB").crop((left, top, max(left + 1, round(x1 * w)), max(top + 1, round(y1 * h)))))
    width, height = max(c.width for c in crops), sum(c.height for c in crops)
    if width * height > MAX_IMAGE_PIXELS:
        raise ValueError("answer image has too many pixels")
    sheet = Image.new("RGB", (width, height), "white")
    y = 0
    for c in crops:
        sheet.paste(c, (0, y))
        y += c.height
    out = io.BytesIO()
    sheet.save(out, "PNG")
    return out.getvalue()


def gather_package(package: GtPackage, split: str, supported: frozenset[str] = frozenset({"maths"}),
                   render: Callable[[bytes, int], list[bytes]] | None = None) -> Gathered:
    """Requests for one package's scripts on `split`. Rows that cannot be marked are counted with a reason, never as 0.

    Blank answers (mark 0, notes starting `blank`) are counted and not evaluated: they have no region, so there is no
    image to read, and "refers an empty page" is a different measurement. An empty mark is skipped. A mark without a
    region is skipped. An error from the scheme adapter, the PDF or the crop skips that one item.
    """
    got = Gathered(package.code, package.subject, split, len(package.scripts))
    if not package.scripts:
        return got                                           # an empty side: open nothing
    wanted = set(package.scripts)
    items = [i for i in load_marks_csv(package.path / "marks.csv", package.code, split) if i.script in wanted]
    got.rows = len(items)
    second = package.path / "marks_second.csv"
    if second.is_file():
        got.agreement = human_agreement(items, load_marks_csv(second, package.code, split))
    got.blank = sum(i.is_blank for i in items)
    todo = [i for i in items if not i.is_blank]
    if (no_mark := sum(i.mark is None for i in todo)):
        got.skipped["no agreed mark (empty mark)"] += no_mark
    todo = [i for i in todo if i.mark is not None]
    if package.subject not in supported:
        got.skipped[THEORY_SKIP if package.subject == "theory" else f"no {package.subject} marker"] += len(todo)
        return got
    if not todo:
        return got
    scheme, doc = load_scheme_doc(package.path / "scheme.json")
    try:
        scheme = eval_scheme(scheme, doc)
    except SchemeError as exc:
        raise GroundTruthError([f"scheme.json cannot be activated for evaluation: {exc}"]) from None
    titles = {q["id"]: q["title"] for q in doc["questions"] if isinstance(q.get("title"), str)}
    regions = load_regions(package.path / "regions.json", {i.script for i in todo})
    render = render or _render_pdf
    pages: list[bytes] | None = None
    page_script, pdf_error = None, ""
    for item in sorted(todo, key=lambda i: i.script):        # one PDF in memory at a time
        boxes = regions.get(item.script, {}).get(item.question_id)
        if not boxes:
            got.skipped["no region for the answer"] += 1
            continue
        if item.script != page_script:
            page_script, pages, pdf_error = item.script, None, ""
            try:
                pages = render((package.path / "scripts" / f"{item.script}.pdf").read_bytes(), RENDER_DPI)
            except Exception as exc:                          # missing, malformed or oversized PDF: untrusted input
                pdf_error = f"script PDF unusable ({type(exc).__name__})"
        if pages is None:
            got.skipped[pdf_error] += 1
            continue
        try:
            req = from_scheme(scheme, item.question_id, set_id=scheme.set_id, subject=package.subject,
                              question_text=titles.get(item.question_id, ""), option_id=item.part or None)
            req = dataclasses.replace(req, answer_image=crop_answer(pages, boxes))
        except (ValueError, SchemeError, KeyError) as exc:    # includes an unknown question or option
            got.skipped[f"{type(exc).__name__}: {str(exc)[:80]}"] += 1
            continue
        got.pairs.append((item, req))
    return got


def _render_pdf(data: bytes, dpi: int) -> list[bytes]:
    from karma_web import pdfs
    return pdfs.render_pages(data, dpi)


def gather(packages: list[GtPackage], split: str, supported: frozenset[str] = frozenset({"maths"}),
           render: Callable[[bytes, int], list[bytes]] | None = None) -> list[Gathered]:
    return [gather_package(p, split, supported, render) for p in packages]


def measure_cer(transcripts: dict[tuple[str, str], str], read_text: Callable[[str, str], str]) -> float | None:
    """Character error rate over typed transcripts, `[?]` spans excluded. `read_text(script, question_id)` is the reader
    under test. None when there is nothing to measure."""
    distance = length = 0
    for (script, question_id), reference in transcripts.items():
        d, n = cer_distance(reference, read_text(script, question_id))
        distance, length = distance + d, length + n
    return distance / length if length else None


class _ReadOnce:
    """Keeps what the reader read in each image, so marking again at another limit does not read it again."""

    def __init__(self, reader) -> None:
        self.reader, self.name, self._seen = reader, reader.name, {}

    def read(self, image: bytes):
        key = hashlib.sha256(image).digest()
        if key not in self._seen:
            self._seen[key] = tuple(self.reader.read(image))
        return self._seen[key]


def _default_reader() -> _ReadOnce:
    from karma_ml.factory import TexTellerReader               # lazy, like the markers below
    return _ReadOnce(TexTellerReader())


def _default_service(reader=None, threshold: float = 0.0) -> tuple[MarkingService, frozenset[str]]:
    """The maths marker (threshold 0, so eligibility is independent of the fitted threshold) and the subjects it covers.
    There is no text reader in karma_ml.factory yet, so the choice marker refers what it cannot read."""
    from karma.automark import ChoiceMarker, MathsMarker      # lazy: heavy imports only on the real run path
    from karma.automark.service import QuestionMarker
    return QuestionMarker(MathsMarker(reader=reader or _default_reader(), threshold=threshold),
                          ChoiceMarker(None, threshold=0.0)), frozenset({"maths"})


def at_limits(pairs: list[Pair], service_at: Callable[[float], MarkingService], split: str) -> dict[float, dict]:
    """The summary at each of `LIMITS`. Every answer is marked again with the marker set to that limit, because the
    marker also uses its limit to doubt other lines: filtering one run by confidence would give different counts."""
    if split != "calibration":
        raise ValueError("a limit is chosen on calibration scripts only")
    return {limit: summarise(run(pairs, service_at(limit), split).outcomes, limit) for limit in LIMITS}


def _pool(pairs: list[tuple[int, int] | None]) -> tuple[int, int] | None:
    got = [p for p in pairs if p]
    return (sum(a for a, _ in got), sum(n for _, n in got)) if got else None


def _write(out: Path, text: str, evaluation: Evaluation | None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(text, encoding="utf-8")
    if evaluation:
        with open(out / "items.jsonl", "w", encoding="utf-8", newline="\n") as handle:
            for r in evaluation.runs:
                handle.writelines(json.dumps(rec, sort_keys=True) + "\n" for rec in r.records)


def package_rows(gathered: list[Gathered], evaluation: Evaluation | None) -> list[report.PackageRow]:
    """Per package and subject: how many items the machine marked, referred and skipped, plus blanks and agreement."""
    rows = []
    for g in gathered:
        mine = [o for o in (evaluation.outcomes if evaluation else []) if o.item_id.split("/", 1)[0] == g.package]
        applied = evaluation.applied if evaluation else {}
        auto = sum(o.is_auto(_threshold_for(applied, o)) for o in mine) if evaluation else None
        rows.append(report.PackageRow(g.package, g.subject, g.split, g.scripts, auto,
                                      len(mine) - auto if auto is not None else None, dict(g.skipped), g.blank,
                                      g.agreement))
    return rows


def _empty_reason(split: str, gathered: list[Gathered]) -> str | None:
    if gathered and not any(g.scripts for g in gathered):
        return f"no {split} scripts in any package, so the {split} side is empty: no threshold and no result"
    return None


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
    split = "test" if args.final else "calibration"
    packages, notes = discover(data / "groundtruth", "final" if args.final else "calibration")
    reason, evaluation, kw, gathered, limits = "; ".join([report.NOT_READY, *notes]), None, {}, [], {}
    if packages:
        try:
            reader = _default_reader()
            service, supported = _default_service(reader)
            gathered = gather(packages, split, supported)
            pairs = [p for g in gathered for p in g.pairs]
            kw = {"n_blank": sum(g.blank for g in gathered), "n_skipped": sum(sum(g.skipped.values()) for g in gathered),
                  "agreement": _pool([g.agreement for g in gathered])}
            if pairs:
                evaluation = evaluate({split: pairs}, service, final=args.final, base_thresholds=base)
                if not args.final:                        # comparing limits on the test side would be tuning on it
                    limits = at_limits(pairs, lambda limit: _default_service(reader, limit)[0], split)
            else:
                reason = _empty_reason(split, gathered) or \
                    f"no {split} item could be marked: every item was skipped (see the package table)"
        except (GroundTruthError, SchemeError, OSError, ValueError) as exc:
            print(f"error: ground truth unusable: {exc}", file=sys.stderr)
            return 1
    if evaluation:
        kw.update(n_errors=sum(r.errors for r in evaluation.runs),
                  seconds_per_question=evaluation.seconds_per_question,
                  cpu_rupees_per_hour=args.cpu_rupees_per_hour, questions_per_booklet=args.questions_per_booklet)
    rows = report.build_report(evaluation.summary if evaluation else None, reason=reason, cer_reason=CER_SKIP, **kw)
    package_table = package_rows(gathered, evaluation)
    text = report.to_markdown(rows, package_table, limits)
    _write(out, text, evaluation)
    if args.write_thresholds:
        if evaluation and evaluation.thresholds:
            write_thresholds(args.thresholds, evaluation.thresholds)
        else:
            print("note: no evaluation ran, so thresholds.json was not written", file=sys.stderr)
    print(text)
    print(f"report folder: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
