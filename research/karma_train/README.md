# karma_train: region detector, criterion matcher and mark predictor (proof of concept)

CPU-only training and prediction for automated CBSE answer-book marking. **Every output is a proposal for a
teacher to confirm.** Code lives in `research/karma_train/`; data, weights and runs live under
`<KARMA_DATA_DIR>/karma_train` (see `karma/paths.py`), outside the repo and OneDrive, and never in git.
`config.py` resolves paths when they are read, creates no folder on import, and the scripts refuse to write
inside the repo checkout.

**Status: training on student booklets is paused** until the integrator confirms we may use them. Do not run
`build_dataset`, `extract_readings`, `train_*` or `predict` on student booklets until then.

## Layout

```
<KARMA_DATA_DIR>/karma_train
├── raw\                    booklets: <Subject>\<ID>\ (student data: keep private)
├── weights\                ALL weights, one place
│   ├── pretrained\         downloaded / existing models, used as-is
│   └── trained\            produced by this project
│       ├── region_detector\    best.pt, last.pt (resume), metrics.json
│       └── criterion_matcher\  matcher.joblib, metrics.json
├── data\                   built from the raw booklets
│   ├── pages\<id>\p###.png     rendered at 150 dpi
│   ├── crops\<box id>.png      evidence (orange) boxes
│   ├── annotations.json        pages + boxes + criteria, with train/val split
│   └── readings.json           OCR of every evidence crop
└── runs\                   logs, prediction outputs
```

Python 3.13 environment: see `requirements.txt`. If `KARMA_DATA_DIR` points inside the repo, every script refuses
to write. `research/karma_train/.gitignore` also ignores these file names as a second line of defence.

### Weights manifest

| Folder (`weights\pretrained\`) | Source | Used by |
|---|---|---|
| `ppocrv5_server_det`, `ppocrv5_server_rec` | PaddleOCR PP-OCRv5 server, ONNX (from KARMA_DATA) | line detection + reading |
| `trocr-base-handwritten` | HF `microsoft/trocr-base-handwritten` (from KARMA_DATA) | line reading |
| `trocr-small-handwritten` | HF `microsoft/trocr-small-handwritten` (downloaded) | not used: produced hallucinated text on these scans |
| `all-MiniLM-L6-v2` | HF `sentence-transformers/all-MiniLM-L6-v2`, ONNX (from KARMA_DATA) | semantic similarity feature |
| `fasterrcnn_mobilenet_v3_large_fpn_coco` | torchvision COCO checkpoint (downloaded) | detector initialisation |
| `texteller3`, `mobilenet_v3` | from KARMA_DATA | kept for future maths/layout work |

Items marked "from KARMA_DATA" are copied (or hardlinked) from `<KARMA_DATA_DIR>/models`. Do not edit hardlinked
files in place (that changes both copies); delete-and-replace is safe.

## Commands

From the repo root, with a venv built from `research/karma_train/requirements.txt`:

```powershell
$env:PYTHONIOENCODING='utf-8'
.venv\Scripts\python.exe -m research.karma_train.build_dataset        # render pages, crops, annotations.json
.venv\Scripts\python.exe -m research.karma_train.train_detector --epochs 20 --threads 10   # add --resume to continue
.venv\Scripts\python.exe -m research.karma_train.extract_readings     # PP-OCRv5 + TrOCR-base over evidence crops
.venv\Scripts\python.exe -m research.karma_train.train_matcher
.venv\Scripts\python.exe -m research.karma_train.predict --booklet MAT-04
.venv\Scripts\python.exe -m research.karma_train.predict --pdf answers.pdf --scheme scheme.json --out result.json
```

## Models

1. **Region detector**: Faster R-CNN MobileNetV3-Large-FPN, COCO-pretrained, fine-tuned on two classes:
   `answer_region` (green) and `evidence` (orange). Rendered pages only (never the annotated PDF).
   Augmentation: random 90° rotation (some scans are sideways) and contrast/brightness jitter.
   Metric: VOC AP@0.5 per class on the validation booklets.
2. **Handwriting readers** (pretrained, not fine-tuned): PP-OCRv5 detector finds text lines; PP-OCRv5 and
   TrOCR-base each read them. TrOCR was not fine-tuned because the sample's `observed` text is a paraphrase,
   not a verbatim transcription.
3. **Criterion matcher**: features comparing readings with the expected answer (fuzzy partial/token-set
   ratios per reader, number overlap, option-letter hit, MiniLM cosine, OCR confidence), then logistic
   regression and gradient boosting; the better one on validation AP is kept. One threshold: `p ≥ thr_award`
   proposes full marks. Everything else (no evidence box, empty reading, unclear match, answers out of order)
   goes to `TEACHER_REVIEW` with no mark. **There is no automatic zero.**
4. **Predictor** (`predict.py`): render → detect evidence → read → score every (criterion, box) pair →
   monotone alignment of criteria to boxes in reading order → proposals + JSON report. Alignment and the
   decision rule are in `decide.py` (numpy only, unit-tested with fakes).

## Data caveats (read before trusting any number)

- 12 booklets (1 Science, 6 Maths, 5 English). Split is by whole booklet; validation = `MAT-04`, `ENG-02`.
  These two booklets were also used to choose settings (best detector epoch, matcher model, `thr_award`), so
  the numbers below are **validation** numbers, not held-out test results.
- Labels are heavily skewed: 192 of 195 criteria are MATCH, 1 ATTEMPT_CREDIT, 2 N/A. There are no real wrong
  answers, so the matcher's negatives are **synthetic** (a crop paired with another criterion's expected
  answer). Validation scores therefore measure "is this the right answer for this criterion", not "is this
  student's wrong answer wrong". Real wrong/partial answers are needed before any production claim.
- Region files are `MACHINE_PROPOSED`, not teacher-verified, so detector targets carry their noise.
- The "recorded" marks in the sample (`proposed`) are machine proposals, not a teacher's marks. Agreement with
  them is agreement with another machine, not with a marker.
- A blank examiner/adjudicated value is unknown, never zero.

## Results (2026-12-23, validation booklets MAT-04 + ENG-02)

These are validation numbers (see data caveats), produced before the review fixes: the end-to-end row used the
earlier decision rule that also had an automatic-zero band, which has been removed. They have not been re-run.

| Model | Validation result |
|---|---|
| Region detector (20 epochs, ~2 h CPU; best = epoch 5) | mAP@0.5 **0.49**: answer_region 0.66, evidence 0.33. Later epochs overfit (0.38 at epoch 20). |
| Criterion matcher (GBM chosen) | AUC **0.98**, AP 0.95 on 135 pairs (27 real positives, 108 synthetic negatives); `thr_award` 0.83 |
| End to end, MAT-04 (22 criteria, 1 mark each) | 5 AWARD (all 5 equal the recorded machine proposals), 0 ZERO, 17 TEACHER_REVIEW |

Reading the numbers: the matcher separates the right answer from other questions' answers well, but the
pipeline is limited by the detector, which found only 20 evidence boxes in MAT-04 and misses many short
option answers, so most criteria fall to teacher review. That is the safe direction. Next steps, in order:
teacher-verified region boxes, more booklets (esp. real wrong/partial answers), and a question-number reader
to align evidence with criteria instead of reading order. Exact numbers: `weights\trained\*\metrics.json`
and `runs\predict_*.json`.

## Known limitations / follow-ups

- One evidence box can earn marks for two criteria, and both choices of an OR question can be awarded.
- `predict.load_scheme` also reads `attempt` (it skips criteria not marked ATTEMPTED); the module docstring now says so.
- `train_matcher.py`: a missing `proposed` counts as wrong, and a criterion with no evidence can become a
  correct example with an empty reading.
- `features.py:28`: the word "a" in a reading counts as choosing option (a).
- Marks are floats, not exact fractions as the rest of KARMA requires.
- TrOCR-base was fine-tuned on IAM by Microsoft, which is non-commercial; check the licence before any use beyond research.
- Training on student booklets is paused pending permission; nothing here may be trained or run on them until then.
