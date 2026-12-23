"""Read every evidence crop with the pretrained handwriting readers (PP-OCRv5 + TrOCR). -> data/readings.json
    python -m research.karma_train.extract_readings [--threads 6]
"""
import argparse
import json
import time

import cv2

from . import config as C
from .readers import PPOCR, Detector, TrOCR


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--trocr", default="base", choices=["small", "base", "none"])
    a = ap.parse_args()
    readings = C.out_file(C.READINGS)
    A = json.loads(C.ANNOTATIONS.read_text(encoding="utf-8"))
    done = json.loads(readings.read_text(encoding="utf-8")) if readings.exists() else {}
    det = Detector(a.threads)
    pp = PPOCR(a.threads, det)
    tr = TrOCR(a.trocr, a.threads, det) if a.trocr != "none" else None
    ids = [r["id"] for b in A["booklets"] if b["student"] not in C.EXCLUDE for p in b["pages"] for r in p["boxes"] if r["label"] == "evidence"]
    t0 = time.time()
    for n, rid in enumerate(ids):
        if rid in done:
            continue
        bgr = cv2.imread(str(C.CROPS / f"{rid}.png"))
        text, conf = pp.read(bgr)
        done[rid] = {"ppocr": text, "ppocr_conf": conf, "trocr": tr.read(bgr) if tr else ""}
        if n % 10 == 0:
            print(f"{n + 1}/{len(ids)} {rid} {time.time() - t0:.0f}s | {text[:60]!r} | {done[rid]['trocr'][:60]!r}",
                  flush=True)
            readings.write_text(json.dumps(done, indent=1, ensure_ascii=False), encoding="utf-8")
    readings.write_text(json.dumps(done, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", C.READINGS, len(done))


if __name__ == "__main__":
    main()
