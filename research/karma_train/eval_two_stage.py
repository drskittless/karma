"""Page-level evidence AP@0.5 of the full two-stage detector on the validation booklets.

naive : every predicted box counts (comparable with the v1 single-stage number, which scored this way).
fair  : predictions whose centre falls inside a gold answer region with no evidence labels are ignored (neither
        true nor false positive), because those regions are unlabelled, not empty. Predictions elsewhere count.
    python -m research.karma_train.eval_two_stage [--evidence-thr 0.05]
Trial-run numbers on a small sample: not results.
"""
import argparse
import json

import numpy as np
from PIL import Image

from . import config as C
from . import detect as D
from .train_detector import average_precision


def inside(pt, b):
    return b[0] <= pt[0] <= b[2] and b[1] <= pt[1] <= b[3]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--threads", type=int, default=12)
    ap.add_argument("--region-thr", type=float, default=0.5); ap.add_argument("--evidence-thr", type=float, default=0.05)
    a = ap.parse_args()
    A = json.loads(C.ANNOTATIONS.read_text(encoding="utf-8"))
    rm, em = D.load("regions", a.threads), D.load("evidence", a.threads)
    naive_p, fair_p, gts, n_ignored = [], [], [], 0
    for b in A["booklets"]:
        if b["split"] != "val" or b["student"] in C.EXCLUDE:
            continue
        for p in b["pages"]:
            rgb = np.asarray(Image.open(C.DATA / p["file"]).convert("RGB"))
            _, ev = D.two_stage(rm, em, rgb, a.region_thr, a.evidence_thr)
            gb = np.array([r["xyxy"] for r in p["boxes"] if r["label"] == "evidence"], float).reshape(-1, 4)
            labelled = {r.get("parent") for r in p["boxes"] if r["label"] == "evidence"}
            unlabelled = [r["xyxy"] for r in p["boxes"] if r["label"] == "answer_region" and r["id"] not in labelled]
            pb = np.array([e[0] for e in ev], float).reshape(-1, 4); ps = np.array([e[1] for e in ev], float)
            keep = np.array([not any(inside(((x[0] + x[2]) / 2, (x[1] + x[3]) / 2), u) for u in unlabelled) for x in pb], bool)
            n_ignored += int((~keep).sum())
            ones = lambda n: np.ones(n, int)
            naive_p.append((pb, ps, ones(len(pb)))); fair_p.append((pb[keep], ps[keep], ones(int(keep.sum()))))
            gts.append((gb, ones(len(gb))))
    res = {"evidence_AP50_naive": average_precision(naive_p, gts, 1), "evidence_AP50_fair": average_precision(fair_p, gts, 1),
           "gold_evidence": int(sum(len(g[0]) for g in gts)), "predictions": int(sum(len(x[0]) for x in naive_p)),
           "ignored_in_unlabelled_regions": n_ignored, "region_thr": a.region_thr, "evidence_thr": a.evidence_thr}
    print(json.dumps(res, indent=1))
    C.out_file(C.EVIDENCE_DETECTOR / "pipeline_metrics.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
