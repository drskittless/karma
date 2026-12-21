# Plan: add the bake-off winner (PP-OCRv5 boxes + TexTeller 3) as KARMA's maths reader

Status: **APPROVED 2026-12-21; implemented on feature/maths-reader-texteller except T036 (dropped) and T038 (blocked).**

## Bake-off evidence (option B, 2026-12-21)

40 pages, 417 handwritten maths lines from MathWriting (CC BY-NC-SA, evaluation only), A4 at 200 DPI on ruled pages,
6 CPU threads on a Ryzen 7 8840HS. Full table: `KARMA_DATA/bakeoff/results.md`; code: `karma_ml/ocr_bakeoff/`.

| Candidate | CER | Exact | Flip | Corrected student mistakes | Conf AUROC | s/page | Peak RSS |
|---|---|---|---|---|---|---|---|
| **ppocr5_texteller** | **0.112** | **0.739** | **0.070** | **0 / 62** | 0.797 (0.925 composed) | 16.7 | 2.5 GB |
| paddleocr_vl | 0.129 | 0.619 | 0.117 | 1 / 62 | – | 42.4 | 4.2 GB |
| qwen3vl4b | 0.086 | 0.619 | 0.148 | 4 / 62 | – | 87.0 | 15.3 GB |
| ppocr5 (current) | 0.454 | 0.082 | 0.156 | 0 / 62 | 0.881 | 1.0 | 1.2 GB |

Composed student-working lines (unseen by any model): TexTeller CER 0.034, exact 0.913.
Caveats: not Indian handwriting, not real booklet scans; TexTeller's training data includes public HME test sets, so the human-split numbers may be inflated.

## Core design

TexTeller does **not** replace `KARMA_HWR_MODEL`. PP-OCRv5 stays the page reader for every subject (orientation,
question-number markers, page quality, boxes). For maths-routed exams a **second durable stage** reads only answer-content
lines once, at the chosen angle, with TexTeller, into a new `DocumentPage.maths_lines` column. If the stage fails,
capture and manual review are untouched.

## Blockers in current code

1. Model paths default to `D:/KARMA_DATA` (`karma_ml/hwr/recognizers.py:19`, `karma_web/config.py:12`); this machine has no D: and `.claude/launch.json` sets only `KARMA_APP_DIR`, so PP-OCR is probably unavailable on the live server now (pages `text_source='none'`). Verified 2026-12-21.
2. `KARMA_HWR_MODEL=texteller` would run 3× per page (orientation, processing.py:322) and break `find_markers` (needs plain "Ans30" text).
3. `reading._model` hard-codes `threads=4` (reading.py:25) and has no inference lock.
4. M12 grammar (`maths.tokenize`, maths.py:31) refuses π, trig, ±, inequalities — scoring coverage is capped by M12, not only OCR.
5. `MachineScore.model_version` (db.py:318) and `Transcription.source` (db.py:228) are `String(64)`.
6. Bake-off code (`karma_ml/ocr_bakeoff/`, `tests/test_ocr_bakeoff.py`) is untracked — commit only with approval.
7. Licence: D20 rejected CROHME-trained maths models; TexTeller's weights are Apache-2.0 but trained on HME test sets — needs the same pilot-only exception TrOCR got.

## Tasks (dependency order)

| ID | Module | Effort | Work | Acceptance |
|---|---|---|---|---|
| T028 | M24 | 0.25 d | Resolve models from `KARMA_DATA` with a working default; set it in `launch.json`; add TexTeller rows to `models/MANIFEST.tsv`; verify size + sha256 at first load, mismatch → `ReadingUnavailable`. Weights stay in `$KARMA_DATA/models/TexTeller`. | `/api/health` reports PP-OCR and maths-reader state; missing dir → "unavailable", no crash. |
| T029 | M08 | 0.5 d | Move `_merge_lines` (`ocr_bakeoff/candidates.py:35–49`) into `recognizers.py`; use it instead of `_reading_order` (79–90) in `PPOCRv5.read`, `TrOCRLines`, `page_text`. | Superscript and fraction parts join their line; neighbouring lines stay apart; `test_markers` passes; re-run `ppocr5` bake-off: CER drops from 0.454. |
| T030 | M09 | 1 d | `TexTellerLines` in `recognizers.py` (like `TrOCRLines`): `VisionEncoderDecoderModel` on transformers 5, tokenizer via `tokenizers`, TexTeller preprocessing ported verbatim (448², grayscale, mean 0.9545 / std 0.1539, Apache-2.0 attribution), greedy, `use_cache=True`, capped `max_new_tokens` (cap hit → conf 0); mean + min token prob; `read_lines(bgr, boxes)`; name `texteller-3.0@<sha8>`. Fallback if parity fails: subprocess worker in `BAKEOFF_ENV_TT`. | With `KARMA_RUN_MODELS=1`: ≥98% of lines identical to `preds/ppocr5_texteller`, CER within ±0.005. |
| T031 | M12 | 1 d | `karma/scoring/latex.py` `to_linear(latex)`: whitelist token walk, never eval/sympify/parse_expr. Accept digits, single letters, `+ - = ( )`, `\times \cdot \div`, `\frac/\dfrac/\tfrac`, `\sqrt{}`, `^{}`, digit subscripts; drop `\left \right` and spacing; strip leading `\therefore`/`\Rightarrow`. Refuse `\sqrt[n]`, `\pm`, other relations, trig/log, `\pi`, `\text`, `%`, `\circ`, unknown commands, depth > 20, length > `maths.MAX_CHARS`. | ~30 tests incl. hostile input (`\input`, `\def`, 1000 nested braces, huge exponents); SymPy-equal to `score.normalise` on bake-off truth where both succeed. |
| T032 | M02/M24 | 0.5 d | Alembic migration (down_revision `4395aaeaa186`): `exams.reader` String(16) default `""` (empty = from subject: `\bmath` → maths, else text; or explicit `text`/`maths`); `document_pages.maths_lines` JSON nullable. `KARMA_MATHS_MODEL` (default `texteller`, `""` off); `reading.reader_for(exam, settings)`. Admin-only edit, audited `exam_reader_changed`. | "Mathematics"/"Maths (Basic)" → maths; "Science"/"English" → text; override works; teacher/scanner 403. |
| T033 | M09/M23 | 1 d | `_maths_pass` in `process_document` after the PP-OCR loop (processing.py:308–358), before `auto_score` (379–380): oriented image, `_merge_lines` over stored boxes (no second detector run), answer content only (right of the question-number column, below header; scheme areas when active). Per-line `{latex, text, confidence, min_conf, box, model}`, commit per page; audit `maths_reading_done` / `maths_reading_failed`; failure leaves the document `processed` with a note. | Stub model: lines filled, PP-OCR lines and markers unchanged; English never calls it; failure still markable manually; resumes after restart. |
| T034 | M12/M14 | 0.5 d | `answer_areas` (processing.py:155) collects `maths_lines`; `score_booklet` (autoscore.py:87–97) runs `verify_step` on the linear text, empty → REFER, no maths lines → PP-OCR fallback; MCQ stays on PP-OCR. `needs_teacher` if not award, conf < max(`review_threshold`, `MATHS_MIN_CONF`) or `min_conf` < `MATHS_MIN_TOKEN`. `MODEL_VERSION` names the reader used (≤ 64 chars). | "x = 4" vs check 4 → award; `\pm` → teacher; low conf → teacher; bad transition → not evidenced. |
| T035 | M08 | 0.5 d | Region-read endpoint (api.py:981–996) uses `reader_for`; maths returns linear text (else raw LaTeX) plus `latex`; stored as unconfirmed `model:texteller-3.0@…`. Per-model inference lock in reading.py, 503 after 30 s busy. MarkingPage shows linear text with a LaTeX toggle. | Stub reader; `ReadingUnavailable` → 503 and manual transcription still works. |
| T036 | M21 | 1.5–2 d | Speed, each step kept only if CER and flip stay within ±0.005: (a) reuse boxes, (b) answer content only, skip empty pages, (c) batch crops ×8, (d) token cap, (e) 6 threads vs 2×3, (f) torch dynamic int8, (g) ONNX fp32/int8 (adopt if ≥ 1.5× faster; removes torch from runtime). Measure s/page, s per 32-page booklet (median/p95), peak RSS. | Report. Honest estimate: ~4–7 s per written page → **2–4 min per booklet; 45 s is not reachable on 4–6 CPU cores** (the 3-angle PP-OCR pass alone ≈ 96 s/booklet). |
| T037 | M21 | 0.5 d | `karma_integrated` bake-off candidate calling KARMA's own functions; calibrate `MATHS_MIN_CONF` / `MATHS_MIN_TOKEN` where confident lines reach ≥ 0.97 SymPy-equivalent precision; report coverage. | CER ≤ 0.117, exact ≥ 0.72, flip ≤ 0.075, correction = 0, AUROC ≥ 0.78. |
| T038 | M20/M21 | 1–2 wk data + 1 d | Validation gate before any real exam: 40–60 pages from ≥ 15 volunteer writers on real CBSE ruled booklets at 200 DPI on the target scanner, ≥ 25% deliberately wrong steps plus crossings-out, rough work, fractions, roots, powers, trig; double transcription and double marking with adjudication; written data rights. | False award among confident machine awards ≤ 1% (95% upper CI ≤ 2%); 0 corrected mistakes; flip ≤ 5%; human-line CER ≤ 0.10; worst single writer's false-award rate ≤ 3%; coverage and speed reported. Only then may the admin enable AI for an exam (written authorisation, D27). |
| T039 | docs | 0.25 d | MODULES.md (M08, M09, M14), DECISIONS.md D41, TASKS.md T028–T038, DATABASE.md, API_INDEX.md, INSTALL_WINDOWS.md, SESSION.md; `graphify update .`. | Docs match code. |

About 8 engineering days, plus collecting the validation pages.

## Degradation, audit, tests

- Model missing/slow/failing → maths stage skipped or abandoned with an audit entry and document note; PP-OCR lines stay; manual marking and the PP-OCR scorer keep working.
- Model version recorded in `maths_lines[].model`, `MachineScore.model_version`, `Transcription.source`.
- Default pytest needs no model (stub readers in `RECOGNISERS`); real-model tests only with `KARMA_RUN_MODELS=1`.

## Risks

- transformers 5 may not reproduce the bake-off outputs (subprocess fallback).
- Human-split numbers may be inflated by HME test-set training.
- The decoder could still "correct" mistakes; only 62 false equations were tested (0 corrected; 95% upper bound ≈ 5%).
- Confidence may be poorly calibrated on Indian handwriting.
- About 2.5 GB more RAM on the server.
- Line merging can join two real lines when one detector box is tall.

## Open questions for the user

1. Speed: accept a background maths stage of ~2–4 min per booklet, or try the GTX 1650 (outside the CPU-only spec)?
2. Licence: grant a pilot-only exception for TexTeller, as for TrOCR (D20)?
3. Routing: explicit `exams.reader` field (migration) or subject keyword only?
4. Who are the volunteer writers and the two markers; is written data-rights consent in place?
5. Should science numericals later use the maths reader?
6. Should teachers see linear text or rendered LaTeX?
