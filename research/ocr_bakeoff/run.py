"""Run one OCR bake-off candidate over a folder of page PNGs.

python -m research.ocr_bakeoff.run --candidate NAME --pages DIR --out DIR --threads 6 [--limit N] [--force]

Writes OUT/<candidate>/<page_stem>.json per page and OUT/<candidate>/_meta.json (load time, versions, settings).
Per-page seconds are wall-clock for read() only; peak_rss_mb is the max RSS of this process plus all children
(llama-server) sampled every 50 ms during that page. ppocr5_texteller must run with BAKEOFF_ENV_TT's python.
"""
from __future__ import annotations

import argparse
import os
import sys


def _cap_threads(n: int) -> None:
    for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS",
              "VECLIB_MAXIMUM_THREADS", "TORCH_NUM_THREADS"):
        os.environ[k] = str(n)
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")            # models are local; never fetch at run time
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")


class _PeakRSS:
    """Background sampler of RSS for this process + descendants."""

    def __init__(self) -> None:
        import threading
        import psutil
        self.p, self.peak, self.stop = psutil.Process(), 0, threading.Event()
        self.t = threading.Thread(target=self._loop, daemon=True)

    def _now(self) -> int:
        total = self.p.memory_info().rss
        for c in self.p.children(recursive=True):
            try:
                total += c.memory_info().rss
            except Exception:
                pass
        return total

    def _loop(self) -> None:
        while not self.stop.wait(0.05):
            self.peak = max(self.peak, self._now())

    def __enter__(self):
        self.peak = self._now(); self.t.start(); return self

    def __exit__(self, *a):
        self.stop.set(); self.t.join(); self.peak = max(self.peak, self._now())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--pages", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--force", action="store_true", help="re-run pages whose JSON already exists")
    a = ap.parse_args(argv)
    _cap_threads(a.threads)

    import json
    import platform
    import time
    from pathlib import Path
    from .candidates import CANDIDATES

    if a.candidate not in CANDIDATES:
        ap.error(f"unknown candidate {a.candidate}; choose from {sorted(CANDIDATES)}")
    try:
        import torch
        torch.set_num_threads(a.threads)
        torch.set_num_interop_threads(1)
    except ImportError:
        pass

    pages = sorted(Path(a.pages).glob("*.png"))
    if a.limit:
        pages = pages[:a.limit]
    out = Path(a.out) / a.candidate
    out.mkdir(parents=True, exist_ok=True)

    cand = CANDIDATES[a.candidate](a.threads)
    t0 = time.perf_counter()
    with _PeakRSS() as m:
        settings = cand.load()
    meta = {"candidate": a.candidate, "load_seconds": round(time.perf_counter() - t0, 2),
            "load_peak_rss_mb": round(m.peak / 2**20, 1), "threads": a.threads, "python": sys.version.split()[0],
            "platform": platform.platform(), "cpu": platform.processor(), "settings": settings, "pages": []}
    try:
        for png in pages:
            dst = out / f"{png.stem}.json"
            if dst.exists() and not a.force:
                print(f"skip {png.stem}"); continue
            err = None
            with _PeakRSS() as m:
                t = time.perf_counter()
                try:
                    lines, raw = cand.read(png)
                except Exception as e:                       # record and continue; a failure is a result too
                    lines, raw, err = [], "", f"{type(e).__name__}: {e}"
                secs = time.perf_counter() - t
            rec = {"page": png.stem, "candidate": a.candidate, "lines": lines, "raw": raw,
                   "seconds": round(secs, 3), "peak_rss_mb": round(m.peak / 2**20, 1)}
            if err:
                rec["error"] = err
            if getattr(cand, "last_timings", None):
                rec["llama_timings"] = cand.last_timings
            dst.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            meta["pages"].append(png.stem)
            print(f"{png.stem}: {secs:.1f}s  rss {rec['peak_rss_mb']:.0f} MB  lines {len(lines)}" + (f"  ERROR {err}" if err else ""))
    finally:
        if hasattr(cand, "close"):
            cand.close()
        (out / "_meta.json").write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
