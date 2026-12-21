"""Extract English CBSE Class X board papers and marking schemes from the downloaded zips.

Drops files whose path says Hindi, and visually-impaired (B / Blind / VI) variants. Measures the Devanagari
share of each kept PDF's text, so bilingual question papers are visible rather than assumed English-only.
Writes <KARMA_DATA_DIR>/datasets/cbse/EXTRACTED.tsv (path, source zip, sha256, devanagari share).
Usage: python scripts/extract_cbse.py [data root; default karma.paths.data_dir()]
"""
import hashlib
import re
import sys
import zipfile
from pathlib import Path

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from karma import paths  # noqa: E402

ROOT = (Path(sys.argv[1]) if len(sys.argv) > 1 else paths.data_dir()) / "datasets" / "cbse"
SKIP = re.compile(r"hindi|blind|visually|\(b\)|\bb_|30 b|430 b|31 \(b\)|v\.i\.|for vi\b", re.I)


def devanagari_share(pdf: Path) -> float:
    try:
        r = PdfReader(pdf)
        text = "".join((p.extract_text() or "") for p in r.pages[:3])
    except Exception:
        return -1.0
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return -1.0                                   # scanned image, no text layer
    return sum("\u0900" <= c <= "\u097f" for c in letters) / len(letters)


rows = ["path\tsource_zip\tsha256\tdevanagari_share"]
for z in sorted((ROOT / "board_zips").glob("*/*.zip")):
    year, kind = z.parent.name, z.stem.split("_", 1)[0]           # qp | ms
    with zipfile.ZipFile(z) as zf:
        for info in zf.infolist():
            name = info.filename
            if info.is_dir() or not name.lower().endswith(".pdf") or SKIP.search(name):
                continue
            subject = "science" if "scien" in name.lower() or "sceince" in name.lower() else (
                "maths_basic" if re.search(r"basic|\b430|_241_|241_", name, re.I) else "maths_standard")
            out = ROOT / f"board_{year}" / kind / subject / Path(name).name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(info))
            sha = hashlib.sha256(out.read_bytes()).hexdigest()
            rows.append(f"{out.relative_to(ROOT.parent.parent).as_posix()}\t{z.name}\t{sha}\t{devanagari_share(out):.2f}")

(ROOT / "EXTRACTED.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
print(len(rows) - 1, "PDFs extracted")
