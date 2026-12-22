"""End-to-end proposal of marks for one answer booklet (proof of concept - teacher reviews everything).

  original PDF --render--> pages --region_detector--> evidence boxes --PP-OCRv5 + TrOCR--> readings
  marking scheme (expected answer per criterion) + readings --criterion_matcher--> P(match)
  criteria are aligned to evidence boxes in reading order (monotone DP), then:
     p >= thr_award -> propose full marks | p <= thr_zero -> propose 0 | else -> TEACHER_REVIEW

Usage
  python -m karma_train.predict --booklet MAT-04       # a folder or booklet ID under KARMA_TRAIN_RAW; scheme from its _Assessment.json
  python -m karma_train.predict --pdf answer.pdf --scheme scheme.json [--out result.json]
scheme.json: an _Assessment.json, or a list of {question, criterion_id, expected, maximum, match}.
Only question/criterion_id/expected/maximum/match are read from the scheme; with --booklet, the
recorded proposed marks are used afterwards only to report agreement.
"""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import torch

from . import config as C
from .features import MiniLM, featurize
from .readers import PPOCR, Detector, TrOCR
from .train_detector import build_model


def render(pdf, dpi=C.RENDER_DPI):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(str(pdf))
    return [np.asarray(doc[i].render(scale=dpi / 72).to_pil().convert("RGB")) for i in range(len(doc))]


def load_detector(threads):
    torch.set_num_threads(threads)
    ck = torch.load(C.REGION_DETECTOR / "best.pt", map_location="cpu", weights_only=False)
    m = build_model(coco=False); m.load_state_dict(ck["model"]); return m.eval()


@torch.inference_mode()
def detect(model, rgb, score_thr=0.4):
    x = torch.from_numpy(rgb).permute(2, 0, 1).float() / 255
    o = model([x])[0]
    keep = o["scores"] >= score_thr
    return [(C.DET_CLASSES[int(l)], [int(v) for v in b], float(s))
            for b, l, s in zip(o["boxes"][keep], o["labels"][keep], o["scores"][keep])]


def align(P, none_logp=np.log(0.05)):
    """P[i, j] = P(criterion i matched by box j), boxes in reading order. Box indices along the criteria are
    non-decreasing (criteria of one question may share a box); a criterion may also get no box (-1)."""
    n, m = P.shape
    L = np.log(np.clip(P, 1e-6, 1))
    prev = np.full(m + 1, -np.inf); prev[0] = 0.0        # state k: last used box = k-1 (k=0: none yet)
    back = []
    for i in range(n):
        pm, pa = np.empty(m + 1), np.empty(m + 1, int)  # prefix max of prev over states <= k
        best, arg = -np.inf, 0
        for k in range(m + 1):
            if prev[k] > best:
                best, arg = prev[k], k
            pm[k], pa[k] = best, arg
        cur = prev + none_logp; src = np.arange(m + 1); took = np.zeros(m + 1, bool)
        tk = pm[1:] + L[i]                               # take box j: from any state <= j+1
        better = tk > cur[1:]
        cur[1:][better] = tk[better]; src[1:][better] = pa[1:][better]; took[1:][better] = True
        back.append((src, took)); prev = cur
    k = int(np.argmax(prev)); out = []
    for i in range(n - 1, -1, -1):
        src, took = back[i]
        out.append(k - 1 if took[k] else -1); k = int(src[k])
    return out[::-1]


def load_scheme(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    crits = d["criteria"] if isinstance(d, dict) else d
    return [c for c in crits if c.get("expected") and c.get("maximum") and c.get("attempt", "ATTEMPTED") == "ATTEMPTED"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--booklet"); ap.add_argument("--pdf"); ap.add_argument("--scheme"); ap.add_argument("--out")
    ap.add_argument("--threads", type=int, default=8); ap.add_argument("--det-thr", type=float, default=0.4)
    a = ap.parse_args()
    if a.booklet:
        d = Path(a.booklet)
        if not d.is_dir():                                   # allow a bare ID such as MAT-04
            d = next(x for x in C.RAW_DATA.glob(f"*/{a.booklet}*") if x.is_dir())
        a.pdf = a.pdf or next(d.glob("*_01_Original.pdf")); a.scheme = a.scheme or next(d.glob("*_Assessment.json"))
    scheme = load_scheme(a.scheme)
    M = joblib.load(C.MATCHER / "matcher.joblib")
    det_model = load_detector(a.threads); det = Detector(a.threads); pp = PPOCR(a.threads, det); tr = TrOCR("base", a.threads, det)
    boxes = []
    for pi, rgb in enumerate(render(a.pdf)):
        ev = sorted([b for b in detect(det_model, rgb, a.det_thr) if b[0] == "evidence"], key=lambda b: (b[1][1], b[1][0]))
        bgr = np.ascontiguousarray(rgb[..., ::-1])
        for _, (x0, y0, x1, y1), s in ev:
            crop = bgr[max(0, y0 - 6):y1 + 6, max(0, x0 - 6):x1 + 6]
            t, c = pp.read(crop)
            boxes.append({"page": pi + 1, "xyxy": [x0, y0, x1, y1], "det_score": s, "ppocr": t, "ppocr_conf": c, "trocr": tr.read(crop)})
        print(f"page {pi + 1}: {len(ev)} evidence boxes", flush=True)
    enc = MiniLM(a.threads)
    result = {"pdf": str(a.pdf), "scheme": str(a.scheme), "boxes": boxes, "criteria": [],
              "note": "PROPOSALS ONLY - every mark is for teacher confirmation"}
    if boxes and scheme:
        E = enc.embed([c["expected"] for c in scheme]); R = enc.embed([(b["ppocr"] + "\n" + b["trocr"])[:1000] for b in boxes])
        X = np.array([featurize(c["expected"], c.get("match"), b["ppocr"], b["trocr"], b["ppocr_conf"], float(E[i] @ R[j]))
                      for i, c in enumerate(scheme) for j, b in enumerate(boxes)], np.float32)
        P = M["model"].predict_proba(X)[:, 1].reshape(len(scheme), len(boxes))
        assign = align(P)
    else:
        P, assign = np.zeros((len(scheme), 0)), [-1] * len(scheme)
    agree = []
    for i, c in enumerate(scheme):
        j = assign[i]; p = float(P[i, j]) if j >= 0 else 0.0
        status = "AWARD" if p >= M["thr_award"] else ("ZERO" if p <= M["thr_zero"] else "TEACHER_REVIEW")
        prop = c["maximum"] if status == "AWARD" else (0 if status == "ZERO" else None)
        rec = {"question": c.get("question"), "criterion_id": c.get("criterion_id"), "expected": c["expected"],
               "maximum": c["maximum"], "p_match": round(p, 3), "status": status, "proposed_marks": prop,
               "evidence_box": j if j >= 0 else None,
               "reading": (boxes[j]["ppocr"] + " || " + boxes[j]["trocr"]) if j >= 0 else ""}
        if a.booklet and c.get("proposed") is not None:
            rec["recorded_proposed"] = c["proposed"]; agree.append((prop, c["proposed"]))
        result["criteria"].append(rec)
    st = [r["status"] for r in result["criteria"]]
    result["summary"] = {k: st.count(k) for k in ("AWARD", "ZERO", "TEACHER_REVIEW")} | {
        "proposed_total_awarded": sum(r["proposed_marks"] or 0 for r in result["criteria"]),
        "maximum_total": sum(c["maximum"] for c in scheme)}
    if agree:
        dec = [(p, g) for p, g in agree if p is not None]
        result["summary"]["agreement_on_decided"] = (sum(p == g for p, g in dec) / len(dec)) if dec else None
    out = Path(a.out) if a.out else C.RUNS / f"predict_{Path(a.pdf).stem}.json"
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result["summary"], indent=1)); print("wrote", out)


if __name__ == "__main__":
    main()
