#!/usr/bin/env bash
# Download runtime model weights and reference datasets to $KARMA_DATA_DIR (see karma/paths.py for the default). Research-only downloads (see research/,
# not the app) live in research/fetch_research_data.sh.
# Every file is logged in MANIFEST.tsv with source URL, licence and SHA-256.
# Excluded on purpose (non-commercial / unverified / regional-language): see ../KARMA_DOCS/reference/DATASETS.md.
set -u
# Same order as karma/paths.py: KARMA_DATA_DIR, KARMA_DATA, parent of KARMA_APP_DIR, <repo>/../KARMA_DATA.
if [ -n "${KARMA_DATA_DIR:-}" ]; then ROOT="$KARMA_DATA_DIR"
elif [ -n "${KARMA_DATA:-}" ]; then ROOT="$KARMA_DATA"
elif [ -n "${KARMA_APP_DIR:-}" ]; then ROOT="$(dirname "$KARMA_APP_DIR")"
else ROOT="$(cd "$(dirname "$0")/.." && pwd)/../KARMA_DATA"; fi
MAN="$ROOT/MANIFEST.tsv"
mkdir -p "$ROOT"
[ -f "$MAN" ] || printf "path\tlicence\tsha256\tbytes\turl\n" > "$MAN"

get() { # get <relative path> <licence> <url>
  local rel="$1" lic="$2" url="$3" out="$ROOT/$1"
  mkdir -p "$(dirname "$out")"
  if grep -q "^$rel	" "$MAN"; then echo "skip $rel"; return; fi
  echo "get  $rel"
  if curl -fL --retry 5 --retry-delay 5 -C - -o "$out" "$url"; then
    printf "%s\t%s\t%s\t%s\t%s\n" "$rel" "$lic" "$(sha256sum "$out" | cut -d' ' -f1)" "$(stat -c %s "$out")" "$url" >> "$MAN"
  else echo "FAIL $rel <- $url" | tee -a "$ROOT/FAILED.txt"; fi
}
hf() { get "$1" "$2" "https://huggingface.co/$3/resolve/main/$4"; }

# --- Models ---------------------------------------------------------------
# Handwriting recognition candidates (benchmark only until measured on our own samples; D20).
# PP-OCRv5 official ONNX (Apache-2.0): text detector + recogniser (character dict is inside inference.yml).
for R in PP-OCRv5_server_det_onnx PP-OCRv5_server_rec_onnx; do
  for f in inference.onnx inference.yml README.md; do hf "models/hwr/$R/$f" apache-2.0 PaddlePaddle/$R "$f"; done; done
[ "${ONLY_HWR:-0}" = 1 ] && exit 0
# --- CBSE Class X sample papers and marking schemes (reference only, rights unconfirmed) ---
for yr in 2025-26 2026-27; do
  idx="https://cbseacademic.nic.in/sqp_classx_$yr.html"
  for u in $(curl -sL "$idx" | grep -oiE 'href="[^"]*/(MathsStandard|MathsBasic|Science)-(SQP|MS)\.pdf"' | sed -E 's/href="//I;s/"$//' | sort -u); do
    case "$u" in http*) full="$u";; /*) full="https://cbseacademic.nic.in$u";; *) full="https://cbseacademic.nic.in/$u";; esac
    get "datasets/cbse/classx_$yr/$(basename "$u")" cbse-reference-only "$full"
  done
done
# --- CBSE Class X main board exams 2024-2026: question papers (QP) and marking schemes (MS) ---
# Links taken from cbse.gov.in/cbsenew/question-paper.html and marking-scheme.html on 2026-12-18.
# Not published there: 2026 Mathematics Basic QP. Zips may hold Hindi files; extract_cbse.py keeps English only.
B=https://www.cbse.gov.in/cbsenew
while read -r rel path; do
  get "datasets/cbse/board_zips/$rel" cbse-reference-only "$B/$path"
done <<'LIST'
2024/qp_maths_standard.zip question-paper/2024/X/MATHEMATICS_STANDARD.zip
2024/qp_maths_basic.zip question-paper/2024/X/MATHEMATICS_BASIC.zip
2024/qp_science.zip question-paper/2024/X/SCIENCE.zip
2024/ms_maths_standard.zip Marking-Scheme/2024/X/Mathematics_Standard.zip
2024/ms_maths_basic.zip Marking-Scheme/2024/X/Mathematics.zip
2024/ms_science.zip Marking-Scheme/2024/X/Science.zip
2025/qp_maths_standard.zip question-paper/2025/X/041_Mathematics_Standard.zip
2025/qp_maths_basic.zip question-paper/2025/X/241_Mathematics_Basic.zip
2025/qp_science.zip question-paper/2025/X/086_Science.zip
2025/ms_maths.zip Marking-Scheme/2025/X/Math.zip
2025/ms_science.zip Marking-Scheme/2025/X/Science.zip
2026/qp_maths_standard.zip question-paper/2026/X/Mathematics_Standard.zip
2026/qp_science.zip question-paper/2026/X/Science.zip
2026/ms_maths_standard.zip marking-scheme/2026/X/041_MATHEMATICS_STANDARD.zip
2026/ms_maths_basic.zip marking-scheme/2026/X/241_MATHEMATICS_BASIC.zip
2026/ms_science.zip marking-scheme/2026/X/086_SCIENCE.zip
LIST
echo "done. manifest: $MAN"
