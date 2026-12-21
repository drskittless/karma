# Models and data

## KARMA_DATA layout (outside the repo, outside OneDrive)

| Folder | Contents |
|---|---|
| `app/` | `karma.db` (+ WAL, backups), `storage/` (uploaded files), `demo/` |
| `models/` | Model weights, `MANIFEST.tsv`, `MANIFEST_bakeoff.tsv` |
| `bakeoff/` | OCR bake-off pages, predictions, `results.md`, `calibration.md` |
| `CBSE-Maths-6-Sets/` | Six CBSE Class X maths sets (2023-2025, Basic and Standard) used as reference and test material |

## Models in use

- PP-OCRv5 server detection and recognition (ONNX, `models/hwr/`): page reader for every subject (orientation, question-number markers, quality, line boxes). Apache-2.0.
- TexTeller 3 (`models/TexTeller/`, torch on CPU): second-stage maths line reader for maths-routed exams, LaTeX converted to linear text by a whitelist (`karma/scoring/latex.py`). Weights are Apache-2.0, but its training data includes public handwritten-maths test sets, so it is pilot-only and measured accuracy may be inflated (D41).
- Phase 2 (planned): local LLM Qwen3-VL-4B (GGUF, Q4_K_M plus mmproj) served by llama.cpp from `..\tools\llama.cpp`. Not used by the app yet.
- Evaluated and rejected: PaddleOCR-VL-1.6 (CER 0.129), TrOCR (IAM-trained, pilot benchmark only; code in `research/`).

Readers verify each model file's size and SHA-256 against `models/MANIFEST.tsv` before first load; a mismatch or missing file makes the reader report "unavailable" and manual marking continues.

## Licence notes

Dataset and model licences are recorded per file in `MANIFEST.tsv` (path, licence, sha256, bytes, url). Detail and open questions: `docs/product/reference/DATASETS.md` and `docs/product/reference/OCR_MATHS_READER_PLAN.md`. CBSE papers and marking schemes are reference material; public access is not training rights. Datasets with non-commercial licences (IAM, CROHME, MathWriting) are research-sandbox only.

## Rules

- No data, model weights, databases, PDFs or scans in git.
- Synthetic fixtures by default; real material needs explicit data rights and scope.
- Everything runs locally. No student data is sent to cloud services; none are used.
