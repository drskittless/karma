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
- Phase 2 (planned): local LLM Qwen3-VL-4B (GGUF, Q4_K_M plus mmproj) served by llama.cpp (see the llama.cpp section below), text only. Not used by the app yet.
- Evaluated and rejected: PaddleOCR-VL-1.6 (CER 0.129), TrOCR (IAM-trained, pilot benchmark only; code in `research/`).

Readers verify each model file's size and SHA-256 against `models/MANIFEST.tsv` before first load; a mismatch or missing file makes the reader report "unavailable" and manual marking continues.

## llama.cpp

The local LLM is served by `llama-server` from llama.cpp, run by `karma_ml/llm/`. Use build b13599 (`llama-b13599-bin-win-cpu-x64.zip`) from the official ggml-org/llama.cpp GitHub releases.
1. Download the zip from the b13599 release page and check its SHA-256 against the digest shown there.
2. Unzip it to `<KARMA_DATA_DIR>/tools/llama.cpp` (or set `KARMA_LLAMA_CPP_DIR` to another folder holding `llama-server.exe`).
3. Put the Qwen3-VL-4B GGUF under `<KARMA_DATA_DIR>/models/qwen3-vl-4b/` (`Qwen3VL-4B-Instruct-Q4_K_M.gguf`).
Record the build and zip hash in a `VERSION.txt` beside the binary. The server runs on 127.0.0.1 only, CPU only, and loads no multimodal projector. The client ignores system proxy settings and refuses any non-loopback URL. Before starting, `LlamaServer` checks the GGUF's size and SHA-256 against `MANIFEST_bakeoff.tsv` (or `MANIFEST.tsv`) and refuses to start on a missing row or a mismatch.

## Licence notes

Dataset and model licences are recorded per file in `MANIFEST.tsv` (path, licence, sha256, bytes, url). Detail and open questions: `docs/product/reference/DATASETS.md` and `docs/product/reference/OCR_MATHS_READER_PLAN.md`. CBSE papers and marking schemes are reference material; public access is not training rights. Datasets with non-commercial licences (IAM, CROHME, MathWriting) are research-sandbox only.

## Rules

- No data, model weights, databases, PDFs or scans in git. The only exception is the three trained models in `research/karma_train/models/` (K27).
- Synthetic fixtures by default; real material needs explicit data rights and scope.
- Everything runs locally. No student data is sent to cloud services; none are used.
