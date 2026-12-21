"""Benchmark handwriting recognisers on labelled pages: CER, WER and seconds per page (D20).

Sample folder layout (one pair per page; no student data, only consented writers):
    page01.png  (or .jpg / .pdf, first page used)
    page01.txt  exact transcription, one written line per text line
Usage:
    python -m research.hwr.benchmark <KARMA_DATA_DIR>/hwr_samples --models ppocr trocr
Writes <folder>/benchmark_<model>.json. Numbers are valid for that sample set only.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from karma_ml.hwr.recognizers import RECOGNISERS, page_text
from research.hwr.metrics import cer, wer
from research.hwr.trocr import TrOCRLines

READERS = {**RECOGNISERS, "trocr": TrOCRLines}

IMG = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".pdf"}


def load_bgr(path: Path, dpi: int = 200) -> np.ndarray:
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium
        pil = pdfium.PdfDocument(str(path))[0].render(scale=dpi / 72).to_pil()
    else:
        from PIL import Image
        pil = Image.open(path)
    return np.asarray(pil.convert("RGB"))[:, :, ::-1].copy()


def pairs(folder: Path) -> list[tuple[Path, str]]:
    out = []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() in IMG and (t := p.with_suffix(".txt")).exists():
            out.append((p, t.read_text(encoding="utf-8")))
    return out


def run(folder: Path, model: str, threads: int = 8) -> dict:
    data = pairs(folder)
    if not data:
        raise SystemExit(f"no labelled pages (image + same-name .txt) in {folder}")
    rec = READERS[model](threads)
    rows, tot_c, tot_ref = [], 0.0, 0
    for img, ref in data:
        bgr = load_bgr(img)
        t0 = time.perf_counter()
        readings = rec.read(bgr)
        secs = time.perf_counter() - t0
        hyp = page_text(readings)
        n = len(" ".join(ref.split()))
        c = cer(hyp, ref)
        tot_c += c * n; tot_ref += n
        rows.append({"page": img.name, "cer": round(c, 4), "wer": round(wer(hyp, ref), 4), "seconds": round(secs, 2),
                     "lines_read": len(readings), "low_confidence_lines": sum(r.confidence < 0.8 for r in readings),
                     "hypothesis": hyp})
    res = {"model": rec.name, "pages": len(rows),
           "cer_weighted": round(tot_c / max(1, tot_ref), 4),
           "wer_mean": round(float(np.mean([r["wer"] for r in rows])), 4),
           "seconds_per_page_median": round(float(np.median([r["seconds"] for r in rows])), 2),
           "note": "valid only for this sample set; not a general accuracy figure", "per_page": rows}
    (folder / f"benchmark_{model}.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--models", nargs="+", default=["ppocr", "trocr"], choices=sorted(READERS))
    ap.add_argument("--threads", type=int, default=8)
    a = ap.parse_args()
    for m in a.models:
        r = run(a.folder, m, a.threads)
        print(json.dumps({k: v for k, v in r.items() if k != "per_page"}))


if __name__ == "__main__":
    main()
