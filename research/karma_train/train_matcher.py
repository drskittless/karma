"""Train the criterion matcher: P(student's evidence satisfies a marking-scheme criterion).

Positives : each attempted criterion with its own evidence readings (label = proposed == maximum).
Negatives : the same evidence paired with the expected answer of other criteria in that booklet
            (synthetic - the sample has almost no real wrong answers; see README).
Split     : whole booklets (config.VAL_STUDENTS held out).
    python -m research.karma_train.train_matcher [--neg 4]
"""
import argparse
import json
import random

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import config as C
from .features import FEATURES, MiniLM, featurize


def build_rows(neg_per_pos, seed=0):
    rng = random.Random(seed)
    A = json.loads(C.ANNOTATIONS.read_text(encoding="utf-8"))
    R = json.loads(C.READINGS.read_text(encoding="utf-8"))
    rows = []
    for b in A["booklets"]:
        if b["student"] in C.EXCLUDE:
            continue
        crits = [c for c in b["criteria"] if c["attempt"] == "ATTEMPTED" and c["expected"] and c["maximum"]]
        for c in crits:
            reads = [R[e] for e in c["evidence_ids"] if e in R]
            pp = "\n".join(r["ppocr"] for r in reads); tr = "\n".join(r["trocr"] for r in reads)
            conf = float(np.mean([r["ppocr_conf"] for r in reads])) if reads else 0.0
            label = int((c["proposed"] or 0) >= c["maximum"])
            rows.append(dict(student=b["student"], split=b["split"], crit=c["criterion_id"], expected=c["expected"],
                             match=c["match"], pp=pp, tr=tr, conf=conf, y=label, synthetic=0))
            others = [o for o in crits if o is not c and o["expected"].strip().lower() != c["expected"].strip().lower()]
            for o in rng.sample(others, min(neg_per_pos, len(others))):
                rows.append(dict(student=b["student"], split=b["split"], crit=c["criterion_id"] + "|neg|" + o["criterion_id"],
                                 expected=o["expected"], match=o["match"], pp=pp, tr=tr, conf=conf, y=0, synthetic=1))
    return rows


def matrix(rows, enc):
    E = enc.embed([r["expected"] for r in rows])
    Rd = enc.embed([(r["pp"] + "\n" + r["tr"])[:1000] for r in rows])
    cos = (E * Rd).sum(1)
    return np.array([featurize(r["expected"], r["match"], r["pp"], r["tr"], r["conf"], c) for r, c in zip(rows, cos)],
                    np.float32)


def scores(y, p, thr):
    pred = p >= thr
    tp, fp, fn = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum()), int((~pred & (y == 1)).sum())
    return dict(n=int(len(y)), pos=int(y.sum()), auc=float(roc_auc_score(y, p)) if 0 < y.sum() < len(y) else None,
                ap=float(average_precision_score(y, p)) if y.sum() else None,
                precision=tp / max(tp + fp, 1), recall=tp / max(tp + fn, 1),
                accuracy=float((pred == (y == 1)).mean()))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--neg", type=int, default=4); ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()
    rows = build_rows(a.neg)
    X = matrix(rows, MiniLM(a.threads)); y = np.array([r["y"] for r in rows])
    tr = np.array([r["split"] == "train" for r in rows]); va = ~tr
    print(f"rows {len(rows)} | train {tr.sum()} (pos {y[tr].sum()}) | val {va.sum()} (pos {y[va].sum()})")
    models = {"logreg": make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced")),
              "gbm": HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, class_weight="balanced")}
    res = {}
    for k, m in models.items():
        m.fit(X[tr], y[tr]); p = m.predict_proba(X[va])[:, 1]
        res[k] = scores(y[va], p, 0.5); print(k, res[k])
    best = max(res, key=lambda k: (res[k]["ap"] or 0, res[k]["auc"] or 0))
    m = models[best]
    # threshold: propose full marks when p >= hi; everything else goes to a teacher (there is no automatic zero)
    p = m.predict_proba(X[va])[:, 1]
    hi = float(np.quantile(p[y[va] == 0], 0.99)) if (y[va] == 0).any() else 0.9
    hi = min(max(hi, 0.5), 0.98)
    out = C.ensure_dir(C.MATCHER)
    joblib.dump({"model": m, "features": FEATURES, "kind": best, "thr_award": hi}, out / "matcher.joblib")
    meta = {"chosen": best, "val": res, "thr_award": hi, "neg_per_pos": a.neg,
            "val_students": sorted(C.VAL_STUDENTS), "features": FEATURES,
            "caveat": "negatives are synthetic (mismatched expected answers); real wrong answers are absent from the sample"}
    if best == "logreg":
        meta["coef"] = dict(zip(FEATURES, map(float, m[-1].coef_[0])))
    (out / "metrics.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    print("saved", out, "chosen", best, "thr_award", round(hi, 3))


if __name__ == "__main__":
    main()
