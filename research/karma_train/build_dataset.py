"""Render every booklet page from the ORIGINAL PDF (never the annotated one) and join the JSON labels.

Pages are rendered upright as in the review PDF (_02_Bounding-Boxes), where the boxes were drawn: the two PDFs can
carry different /Rotate values (SCI-01 is sideways in the original). A page whose shape still differs from the
review page raises instead of producing misplaced boxes. The review PDF supplies geometry only and never reaches a
model. Examiner ink is masked on every page (preprocess.py). Booklets in config.EXCLUDE are skipped entirely.

Output: data/pages/<student>/p###.png, data/crops/<region id>.png, data/annotations.json
    python -m research.karma_train.build_dataset
"""
import json

import numpy as np
from PIL import Image

from . import config as C
from .preprocess import mask_examiner_ink

SHAPE_TOL = 0.02          # relative aspect-ratio tolerance between a rendered page and its review page


def booklets():
    for d in sorted(C.RAW_DATA.glob("*/*")):
        if d.is_dir() and list(d.glob("*_01_Original.pdf")):
            yield d


def render_upright(page, review_page, scale, label="page"):
    """Render `page` turned to match how `review_page` is displayed (pdfium get_size() is as displayed).
    Returns an RGB array; raises ValueError if the rendered aspect ratio differs from the review page."""
    turn = (review_page.get_rotation() - page.get_rotation()) % 360
    rgb = np.asarray(page.render(scale=scale, rotation=turn).to_pil().convert("RGB"))
    h, w = rgb.shape[:2]
    rw, rh = review_page.get_size()
    if abs(w / h - rw / rh) > SHAPE_TOL * (rw / rh):
        raise ValueError(f"{label}: rendered {w}x{h} does not match the review page {rw:.0f}x{rh:.0f}")
    return rgb


def main():
    import pypdfium2 as pdfium
    C.ensure_dir(C.DATA); C.ensure_dir(C.PAGES); C.ensure_dir(C.CROPS)
    out = {"dpi": C.RENDER_DPI, "classes": C.DET_CLASSES, "excluded": sorted(C.EXCLUDE), "examiner_ink_masked": True,
           "booklets": []}
    scale = C.RENDER_DPI / 72
    for d in booklets():
        sid = d.name.split("_")[0]
        if sid in C.EXCLUDE:
            print(f"{sid}: skipped ({C.EXCLUDE[sid]})"); continue
        regions = json.loads(next(d.glob("*_Regions.json")).read_text(encoding="utf-8"))
        assess = json.loads(next(d.glob("*_Assessment.json")).read_text(encoding="utf-8"))
        pdf = pdfium.PdfDocument(str(next(d.glob("*_01_Original.pdf"))))
        review = pdfium.PdfDocument(str(next(d.glob("*_02_Bounding-Boxes.pdf"))))
        if len(review) != len(pdf):
            raise ValueError(f"{sid}: original has {len(pdf)} pages, review PDF has {len(review)}")
        pdir = C.ensure_dir(C.PAGES / sid)
        pages = []
        for i in range(len(pdf)):
            path = pdir / f"p{i + 1:03d}.png"
            rgb, masked = mask_examiner_ink(render_upright(pdf[i], review[i], scale, f"{sid} page {i + 1}"))
            Image.fromarray(rgb).save(path)
            h, w = rgb.shape[:2]
            pages.append({"page": i + 1, "file": str(path.relative_to(C.DATA)), "w": w, "h": h,
                          "examiner_ink_masked": round(masked, 5), "boxes": []})
        by_id = {}
        for b in regions["boxes"]:
            pg = pages[b["page"] - 1]
            x0, y0, x1, y1 = b["xyxy"]
            px = [round(min(max(x0, 0), 1) * pg["w"]), round(min(max(y0, 0), 1) * pg["h"]),
                  round(min(max(x1, 0), 1) * pg["w"]), round(min(max(y1, 0), 1) * pg["h"])]
            if px[2] - px[0] < 4 or px[3] - px[1] < 4:
                continue
            rec = {"id": b["id"], "label": "answer_region" if b["color"] == "green" else "evidence",
                   "xyxy": px, "reference": b.get("reference", ""), "note": b.get("note", ""),
                   "parent": b.get("parent")}
            pg["boxes"].append(rec)
            by_id[b["id"]] = (pg, rec)
        # evidence crops for the reader / matcher, always rewritten from the masked, upright page
        for rid, (pg, rec) in by_id.items():
            if rec["label"] != "evidence":
                continue
            x0, y0, x1, y1 = rec["xyxy"]
            Image.open(C.DATA / pg["file"]).crop((max(0, x0 - 6), max(0, y0 - 6), x1 + 6, y1 + 6)).save(
                C.out_file(C.CROPS / f"{rid}.png"))
        crits = []
        for c in assess["criteria"]:
            ev = [e.strip() for e in (c.get("evidence_ids") or "").split(",") if e.strip()]
            missing = [e for e in ev if e not in by_id]
            crits.append({k: c.get(k) for k in ("question", "criterion_id", "attempt", "expected", "observed", "match",
                                                 "maximum", "proposed", "examiner", "adjudicated", "criterion_status",
                                                 "note")} | {"evidence_ids": ev, "missing_evidence": missing})
        out["booklets"].append({"student": sid, "subject": d.parent.name, "paper": regions["summary"]["source"],
                                "split": "val" if sid in C.VAL_STUDENTS else "train",
                                "pages": pages, "criteria": crits, "questions": assess["questions"]})
        nb = sum(len(p["boxes"]) for p in pages)
        print(f"{sid}: {len(pages)} pages, {nb} boxes, {len(crits)} criteria"
              + (f", MISSING evidence {sum(len(c['missing_evidence']) for c in crits)}" if any(c['missing_evidence'] for c in crits) else ""))
    C.out_file(C.ANNOTATIONS).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("wrote", C.ANNOTATIONS)


if __name__ == "__main__":
    main()
