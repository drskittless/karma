# karma_train: region detector, criterion matcher and mark predictor (proof of concept)

CPU-only training and prediction for automated CBSE answer-book marking. **Every output is a proposal for a
teacher to confirm.** Code lives in `karma_train/`; data, weights and runs live under `KARMA_TRAIN_ROOT`
(default `D:\KARMA_TRAIN`), outside OneDrive and never in git.

## Layout

```
D:\KARMA_TRAIN
├── karma_train\            code (mirrored in the karma repo at research/karma_train/)
├── weights\                ALL weights, one place
│   ├── pretrained\         downloaded / existing models, used as-is
│   └── trained\            produced by this project
│       ├── region_detector\    best.pt, last.pt (resume), metrics.json
│       └── criterion_matcher\  matcher.joblib, metrics.json
├── data\                   built from the raw booklets (student data: keep private)
│   ├── pages\<id>\p###.png     rendered at 150 dpi
│   ├── crops\<box id>.png      evidence (orange) boxes
│   ├── annotations.json        pages + boxes + criteria, with train/val split
│   └── readings.json           OCR of every evidence crop
├── runs\                   logs, prediction outputs
└── .venv\                  Python 3.13, see requirements.txt
```

Raw booklets are read from `KARMA_TRAIN_RAW` (default `D:\data set NOT FINISHED\<Subject>\<ID>\`).

### Weights manifest

| Folder (`weights\pretrained\`) | Source | Used by |
|---|---|---|
| `ppocrv5_server_det`, `ppocrv5_server_rec` | PaddleOCR PP-OCRv5 server, ONNX (from KARMA_DATA) | line detection + reading |
| `trocr-base-handwritten` | HF `microsoft/trocr-base-handwritten` (from KARMA_DATA) | line reading |
| `trocr-small-handwritten` | HF `microsoft/trocr-small-handwritten` (downloaded) | not used: produced hallucinated text on these scans |
| `all-MiniLM-L6-v2` | HF `sentence-transformers/all-MiniLM-L6-v2`, ONNX (from KARMA_DATA) | semantic similarity feature |
| `fasterrcnn_mobilenet_v3_large_fpn_coco` | torchvision COCO checkpoint (downloaded) | detector initialisation |
| `texteller3`, `mobilenet_v3` | from KARMA_DATA | kept for future maths/layout work |

Items marked "from KARMA_DATA" are **NTFS hardlinks** to `D:\KARMA_DATA\models`: same bytes, no extra disk.
Do not edit them in place (that changes both copies); delete-and-replace is safe.

## Commands

In the karma repo run from the repo root as `python -m research.karma_train.<module>` with a venv built from
`research/karma_train/requirements.txt`; in the standalone copy at `D:\KARMA_TRAIN` use `-m karma_train.<module>`.

```powershell
$env:PYTHONIOENCODING='utf-8'
.venv\Scripts\python.exe -m karma_train.build_dataset        # render pages, crops, annotations.json
.venv\Scripts\python.exe -m karma_train.train_detector --epochs 20 --threads 10   # add --resume to continue
.venv\Scripts\python.exe -m karma_train.extract_readings     # PP-OCRv5 + TrOCR-base over evidence crops
.venv\Scripts\python.exe -m karma_train.train_matcher
.venv\Scripts\python.exe -m karma_train.predict --booklet MAT-04
.venv\Scripts\python.exe -m karma_train.predict --pdf answers.pdf --scheme scheme.json --out result.json
```

## Models

1. **Region detector**: Faster R-CNN MobileNetV3-Large-FPN, COCO-pretrained, fine-tuned on two classes:
   `answer_region` (green) and `evidence` (orange). Rendered pages only (never the annotated PDF).
   Augmentation: random 90° rotation (some scans are sideways) and contrast/brightness jitter.
   Metric: VOC AP@0.5 per class on held-out booklets.
2. **Handwriting readers** (pretrained, not fine-tuned): PP-OCRv5 detector finds text lines; PP-OCRv5 and
   TrOCR-base each read them. TrOCR was not fine-tuned because the sample's `observed` text is a paraphrase,
   not a verbatim transcription.
3. **Criterion matcher**: features comparing readings with the expected answer (fuzzy partial/token-set
   ratios per reader, number overlap, option-letter hit, MiniLM cosine, OCR confidence), then logistic
   regression and gradient boosting; the better one on validation AP is kept. Thresholds: `p ≥ thr_award`
   proposes full marks, `p ≤ thr_zero` proposes 0, anything in between goes to `TEACHER_REVIEW`.
4. **Predictor** (`predict.py`): render → detect evidence → read → score every (criterion, box) pair →
   monotone alignment of criteria to boxes in reading order → proposals + JSON report.

## Data caveats (read before trusting any number)

- 12 booklets (1 Science, 6 Maths, 5 English). Split is by whole booklet; validation = `MAT-04`, `ENG-02`.
- Labels are heavily skewed: 192 of 195 criteria are MATCH, 1 ATTEMPT_CREDIT, 2 N/A. There are no real wrong
  answers, so the matcher's negatives are **synthetic** (a crop paired with another criterion's expected
  answer). Validation scores therefore measure "is this the right answer for this criterion", not "is this
  student's wrong answer wrong". Real wrong/partial answers are needed before any production claim.
- Region files are `MACHINE_PROPOSED`, not teacher-verified, so detector targets carry their noise.
- A blank examiner/adjudicated value is unknown, never zero.

## Results (2026-12-23, validation booklets MAT-04 + ENG-02)

| Model | Validation result |
|---|---|
| Region detector (20 epochs, ~2 h CPU; best = epoch 5) | mAP@0.5 **0.49**: answer_region 0.66, evidence 0.33. Later epochs overfit (0.38 at epoch 20). |
| Criterion matcher (GBM chosen) | AUC **0.98**, AP 0.95 on 135 pairs (27 real positives, 108 synthetic negatives); `thr_award` 0.83 |
| End to end, MAT-04 (22 criteria, 1 mark each) | 5 AWARD (all 5 agree with recorded marks), 0 ZERO, 17 TEACHER_REVIEW |

Reading the numbers: the matcher separates the right answer from other questions' answers well, but the
pipeline is limited by the detector, which found only 20 evidence boxes in MAT-04 and misses many short
option answers, so most criteria fall to teacher review. That is the safe direction. Next steps, in order:
teacher-verified region boxes, more booklets (esp. real wrong/partial answers), and a question-number reader
to align evidence with criteria instead of reading order. Exact numbers: `weights\trained\*\metrics.json`
and `runs\predict_*.json`.
