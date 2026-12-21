# Dataset and model register (M20)

**Location:** `D:\KARMA_DATA` (outside OneDrive). Download script: [scripts/fetch_data.sh](../scripts/fetch_data.sh). Per-file source, licence, SHA-256 and size are in `D:\KARMA_DATA\MANIFEST.tsv`.
**Scope rule (user, 2026-12-18):** English only, no regional languages. Commercially usable licences only in the training pipeline.

## Downloaded

| Item | Use | Licence | Notes |
|---|---|---|---|
| all-MiniLM-L6-v2 (ONNX FP32 + quint8) | Theory retrieval (M13) | Apache-2.0 | English model instead of the report's multilingual MiniLM: English-only scope, smaller, faster on CPU |
| nli-deberta-v3-xsmall (ONNX FP32 + quint8) | Support/contradiction verifier (M13) | Apache-2.0 | Must be fine-tuned on rubric data before use |
| MobileNetV3 small + large (ImageNet) | Layout backbone (M07) | BSD-3-Clause (torchvision) | Backbone only; segmentation head needs training on booklet layouts |
| SNLI | NLI pretraining for verifier | CC BY-SA 4.0 | Share-alike: check obligations for derived models with counsel |
| DocLayNet v1.1 subset | Layout pretraining | CDLA-Permissive-1.0 (per card; HF metadata says "other") | All val + test shards; train shards 0–5, 9, 10, 11, 14, 16, 20, 24. Shards are sorted by document type: 0–7 financial, 8–13 scientific, 13–18 tenders/laws, 18–23 manuals, 23–25 patents. The first pick (0–5) was financial-only and had 1 Formula box (D16) |
| CBSE Class X Maths and Science SQP and marking schemes | Scheme fixtures and unit tests (M11) | Unconfirmed | **Reference only.** Public access is not training rights (REQ-D1) |
| CBSE Class X board exams 2024–2026: question papers + marking schemes, Maths Std, Maths Basic, Science (257 PDFs, 536 MB) | Scheme fixtures, question structure | Unconfirmed, reference only | From cbse.gov.in zips; Hindi and visually-impaired variants dropped by `scripts/extract_cbse.py`. EXTRACTED.tsv: 188 English text, 15 bilingual QPs (no MS), 54 scanned with no text layer (need OCR). Not published: 2026 Maths Basic QP zip, though 2026 Basic sets 430-4/430-5 are inside the Maths Standard zip |

## Not downloaded

| Item | Reason | Action needed |
|---|---|---|
| GNHK (CC BY 4.0) | Official page and GitHub have no working download link; only an unverified third-party Hugging Face mirror exists | Download from GoodNotes yourself, or confirm the mirror is acceptable |
| IAM Handwriting | Non-commercial research only; needs registration | User decision |
| CROHME 2023 | Non-commercial academic licence | User decision (research sandbox only) |
| Google MathWriting | CC BY-NC-SA 4.0 | User decision (research sandbox only) |
| FUNSD | Research only | User decision |
| Doc3D | Rights unverified; very large | Generate synthetic curvature from our own fixtures instead |
| SciEntsBank / Beetle | Mirrors disagree on licence; no authoritative source found | Find the original SemEval-2013 Task 7 terms |
| IIIT-INDIC-HW-WORDS, multilingual MiniLM | Regional languages excluded by user | — |
| All "custom" datasets (Indian English handwriting, difficult handwriting, board maths solutions, step-wise, layout, continuation, paraphrase, misconception, partial-answer) | Cannot be downloaded; must be created with consent and authority | Plan under M20 |
| Evaluated answer sheets, examiner records | Need written authority (REQ-S1) | Gate 1 |

## Why the first downloads are kept small

- **Train from pretrained backbones.** We fine-tune MobileNetV3, MiniLM and DeBERTa-xsmall rather than training from scratch.
- **Use a DocLayNet subset.** Pretraining is only a starting point. Accuracy on answer sheets depends on the custom booklet layout data, not on more general documents. Add more DocLayNet shards only if the learning curve on held-out booklet layouts is still improving.
- **Quantised ONNX copies are kept next to FP32.** The report (p.9) says to compare INT8 with FP32 on the same holdout, and to keep FP32 wherever signs or scores regress.
- **No accuracy or speed figures exist yet.** Nothing here has been benchmarked. Any claim must come from M21 measurements.

## Handwriting models (D20)
| Path | Licence | Note |
|---|---|---|
| models/hwr/PP-OCRv5_server_det_onnx, PP-OCRv5_server_rec_onnx | Apache-2.0 | official PaddlePaddle ONNX |
| models/hwr/trocr-base-handwritten | MIT weights; IAM-trained (NC data) | pilot benchmark only |
| hwr_smoke/ | generated | font-rendered smoke pages, not handwriting |
