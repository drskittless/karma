"""Evaluate the theory pipeline (retrieval + verifier) on a labelled TSV. Evaluation only: no training.

TSV columns: case_id, answer, point_id, point_statement, ticks, expected (supported|contradicted|insufficient)
Labels must come from examiners or a documented developer seed set; report results only for that set.
Usage: python -m research.theory.eval_nli research/theory/theory_eval_seed.tsv [--int8]
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter, defaultdict

from research.theory.scoring_theory import RubricPoint, ThresholdProfile, assess
from research.theory.onnx_models import DebertaNLI, MiniLMEmbedder


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("tsv")
    ap.add_argument("--int8", action="store_true", help="use the quint8 ONNX files")
    ap.add_argument("--support-min", type=float, default=0.5)
    ap.add_argument("--contradiction-max", type=float, default=0.5)
    a = ap.parse_args()
    f = "model_quint8_avx2.onnx" if a.int8 else "model.onnx"
    emb, nli = MiniLMEmbedder(f), DebertaNLI(f)
    profile = ThresholdProfile("eval-unapproved", 3, a.support_min, a.contradiction_max, ("eval", "eval-2"))

    rows = list(csv.DictReader(open(a.tsv, encoding="utf-8"), delimiter="\t"))
    confusion, per_class, t0 = Counter(), defaultdict(lambda: [0, 0]), time.perf_counter()
    for r in rows:
        res = assess(r["answer"], [RubricPoint(r["point_id"], r["point_statement"], int(r["ticks"]))], emb, nli, profile)[0]
        got, want = res.verdict.value, r["expected"]
        confusion[(want, got)] += 1
        per_class[want][0] += got == want
        per_class[want][1] += 1
    secs = time.perf_counter() - t0
    print(json.dumps({
        "models": [emb.version, nli.version], "cases": len(rows), "ms_per_case": round(1000 * secs / max(1, len(rows)), 1),
        "accuracy_by_expected": {k: f"{c}/{n}" for k, (c, n) in per_class.items()},
        "confusion(expected->got)": {f"{w}->{g}": n for (w, g), n in sorted(confusion.items())},
        "note": "valid only for this labelled set; not a general accuracy figure",
    }, indent=1))


if __name__ == "__main__":
    main()
