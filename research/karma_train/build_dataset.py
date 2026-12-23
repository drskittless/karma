"""Render every booklet page from the ORIGINAL PDF (never the annotated one) and join the JSON labels.

Output: data/pages/<student>/p###.png, data/crops/<region id>.png, data/annotations.json
    python -m research.karma_train.build_dataset
"""
import json
from pathlib import Path

import pypdfium2 as pdfium

from . import config as C


def booklets():
    for d in sorted(C.RAW_DATA.glob("*/*")):
        if d.is_dir() and list(d.glob("*_01_Original.pdf")):
            yield d


def main():
    C.ensure_dir(C.DATA); C.ensure_dir(C.PAGES); C.ensure_dir(C.CROPS)
    out = {"dpi": C.RENDER_DPI, "classes": C.DET_CLASSES, "booklets": []}
    scale = C.RENDER_DPI / 72
    for d in booklets():
        sid = d.name.split("_")[0]
        regions = json.loads(next(d.glob("*_Regions.json")).read_text(encoding="utf-8"))
        assess = json.loads(next(d.glob("*_Assessment.json")).read_text(encoding="utf-8"))
        pdf = pdfium.PdfDocument(str(next(d.glob("*_01_Original.pdf"))))
        pdir = C.PAGES / sid
        C.ensure_dir(pdir)
        pages = []
        for i in range(len(pdf)):
            path = pdir / f"p{i + 1:03d}.png"
            if path.exists():
                from PIL import Image
                w, h = Image.open(path).size
            else:
                img = pdf[i].render(scale=scale).to_pil().convert("RGB")      # rotation applied = displayed page
                img.save(path)
                w, h = img.size
            pages.append({"page": i + 1, "file": str(path.relative_to(C.DATA)), "w": w, "h": h, "boxes": []})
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
        # evidence crops for the reader / matcher
        from PIL import Image
        for rid, (pg, rec) in by_id.items():
            if rec["label"] != "evidence":
                continue
            cp = C.CROPS / f"{rid}.png"
            if not cp.exists():
                x0, y0, x1, y1 = rec["xyxy"]
                Image.open(C.DATA / pg["file"]).crop((max(0, x0 - 6), max(0, y0 - 6), x1 + 6, y1 + 6)).save(cp)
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
