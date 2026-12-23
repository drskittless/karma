# karma_train: region detector, criterion matcher and mark predictor (proof of concept)

CPU-only training and prediction for automated CBSE answer-book marking. **Every output is a proposal for a
teacher to confirm.** Code lives in `research/karma_train/`; data, weights and runs live under
`<KARMA_DATA_DIR>/karma_train` (see `karma/paths.py`), outside the repo and OneDrive, and never in git.
`config.py` resolves paths when they are read, creates no folder on import, and the scripts refuse to write
inside the repo checkout.

**Status: trial runs only.** The user ran local trial training on the sample booklets on 2026-12-23/24. Numbers
from those runs are a **trial run, not results** (the integrator asked that they not be quoted as results). The
weights stay under `<KARMA_DATA_DIR>`, are not for deployment, and written training rights for the booklets are
still unconfirmed (`docs/MODELS_AND_DATA.md`: public access is not training rights). `MAT-03` is never used
(`config.EXCLUDE`: recorded as local demo only, no training).

## Layout

```
<KARMA_DATA_DIR>/karma_train
├── raw\                    booklets: <Subject>\<ID>\ (student data: keep private)
├── weights\                ALL weights, one place
│   ├── pretrained\         downloaded / existing models, used as-is
│   └── trained\            produced by this project
│       ├── region_detector\    stage A: best.pt, last.pt (resume), metrics.json
│       ├── evidence_detector\  stage B: best.pt, last.pt, metrics.json, pipeline_metrics.json
│       └── criterion_matcher\  matcher.joblib, metrics.json
├── data\                   built from the raw booklets
│   ├── pages\<id>\p###.png     rendered at 150 dpi, upright as reviewed, examiner ink masked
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
.venv\Scripts\python.exe -m research.karma_train.train_detector --task evidence --epochs 25 --batch 1   # add --resume
.venv\Scripts\python.exe -m research.karma_train.train_detector --task regions --epochs 12 --batch 1
.venv\Scripts\python.exe -m research.karma_train.eval_two_stage      # page-level evidence AP, naive and fair
.venv\Scripts\python.exe -m research.karma_train.extract_readings     # PP-OCRv5 + TrOCR-base over evidence crops
.venv\Scripts\python.exe -m research.karma_train.train_matcher
.venv\Scripts\python.exe -m research.karma_train.predict --booklet MAT-04
.venv\Scripts\python.exe -m research.karma_train.predict --pdf answers.pdf --scheme scheme.json --out result.json
```

Train one detector at a time with `--batch 1`: two trainings at once, or batch 2 alongside other programs, ran
out of committed memory on a 31 GB laptop with a 4 GB page file.

## Page preparation

- **Upright as reviewed.** `build_dataset.render_upright` renders the original page turned to match the review
  PDF's displayed orientation, where the boxes were drawn, and raises if the shape still differs. SCI-01's
  original and review PDFs carry different `/Rotate` values; before this fix all 17 of its pages were rendered
  sideways relative to their boxes. The review PDF supplies geometry only and never reaches a model.
- **Examiner ink masked** (`preprocess.py`). Real scripts carry pink/red examiner ticks and circled marks over
  the answers; a model that sees them can learn "evidence is where the ticks are", which will not hold on
  unmarked scripts. Pink/red saturated pixels are painted white (dilated 2 px) in training and prediction. The
  printed pink margin lines go too. Examiner marks in dark ink cannot be separated by colour and remain.

## Models

1. **Two-stage detector**: Faster R-CNN MobileNetV3-Large-FPN, COCO-pretrained, CPU fine-tuning.
   - Stage A (`--task regions`): `answer_region` (green) on full pages. Green boxes cover the whole booklet.
   - Stage B (`--task evidence`): `evidence` (orange) inside padded answer-region crops. Evidence was annotated
     only for the questions that were assessed: 519 of 698 answer regions (74%) hold no evidence box. A
     single-stage detector trained those unlabelled answers as background, teaching it to ignore evidence. Stage
     B trains only on regions that contain labelled evidence (matched by the box's `parent` id).
   Augmentation: random 90° rotation and contrast/brightness jitter. Metric: VOC AP@0.5 on the validation
   booklets; `eval_two_stage.py` adds page-level evidence AP, scored naive (every prediction counts) and fair
   (predictions inside unlabelled answer regions are ignored).
2. **Handwriting readers** (pretrained, not fine-tuned): PP-OCRv5 detector finds text lines; PP-OCRv5 and
   TrOCR-base each read them. TrOCR was not fine-tuned because the sample's `observed` text is a paraphrase,
   not a verbatim transcription.
3. **Criterion matcher**: features comparing readings with the expected answer (fuzzy partial/token-set
   ratios per reader, number overlap, option-letter hit, MiniLM cosine, OCR confidence), then logistic
   regression and gradient boosting; the better one on validation AP is kept. One threshold: `p ≥ thr_award`
   proposes full marks. Everything else (no evidence box, empty reading, unclear match, answers out of order)
   goes to `TEACHER_REVIEW` with no mark. **There is no automatic zero.**
4. **Predictor** (`predict.py`): render → mask examiner ink → answer regions → evidence in each region → read → score every (criterion, box) pair →
   monotone alignment of criteria to boxes in reading order → proposals + JSON report. Alignment and the
   decision rule are in `decide.py` (numpy only, unit-tested with fakes).

## Data caveats (read before trusting any number)

- 12 booklets (1 Science, 6 Maths, 5 English); 11 are used (`MAT-03` excluded). Split is by whole booklet;
  validation = `MAT-04`, `ENG-02`.
  These two booklets were also used to choose settings (best detector epoch, matcher model, `thr_award`), so
  the numbers below are **validation** numbers, not held-out test results.
- Labels are heavily skewed: 192 of 195 criteria are MATCH, 1 ATTEMPT_CREDIT, 2 N/A. There are no real wrong
  answers, so the matcher's negatives are **synthetic** (a crop paired with another criterion's expected
  answer). Validation scores therefore measure "is this the right answer for this criterion", not "is this
  student's wrong answer wrong". Real wrong/partial answers are needed before any production claim.
- Region files are `MACHINE_PROPOSED`, not teacher-verified, so detector targets carry their noise.
- Evidence boxes exist only for assessed questions (see Models), so evidence metrics cover those answers only.
- The "recorded" marks in the sample (`proposed`) are machine proposals, not a teacher's marks. Agreement with
  them is agreement with another machine, not with a marker.
- A blank examiner/adjudicated value is unknown, never zero.

## Trial run (2026-12-24, validation booklets MAT-04 + ENG-02)

**A trial run, not results.** Two validation booklets were also used to pick epochs, the matcher model and
`thr_award`; the matcher's negatives are synthetic; labels are machine-proposed. Earlier runs (single-stage, no
masking, MAT-03 included, SCI-01 sideways) are superseded and their numbers should not be used.

Booklets used for validation: MAT-04 and ENG-02. MAT-03 was excluded and SCI-01 was rendered upright. Each
detector's best epoch was picked on these same validation booklets, so its best figure flatters it. The weak runs
are listed too.

| Model / step | Run | Figure |
|---|---|---|
| Answer-region detector (full pages) | batch 2, lr 0.01, 12 epochs | best AP50 0.706, reached in the last epoch |
| Answer-region detector | batch 1 (earlier) | best AP50 0.45 |
| Evidence detector (answer-region crops) | batch 2, lr 0.01, 25 epochs | best AP50 0.670 in epoch 3, final epoch 0.382: unstable |
| Evidence detector | batch 1 (earlier) | best AP50 0.662 |
| Two-stage pipeline, evidence on full pages (`eval_two_stage`, region_thr 0.5, evidence_thr 0.05) | batch 2 | AP50 0.069 naive, 0.217 fair; 28 gold boxes; 1956 predictions, 1755 ignored inside unlabelled answer regions, 201 counted |
| Two-stage pipeline | batch 1 (earlier) | AP50 0.182 naive, 0.182 fair; 11 predictions |
| Criterion matcher (logistic regression, thr_award 0.662) | final | val AUC 0.990, AP 0.976 on 135 pairs (27 positive, 108 synthetic negatives); awarded 26 of 27 positives and 2 of 108 negatives |
| End-to-end `predict` on MAT-04 | not run | n/a |

Only 28 evidence boxes are labelled on the validation pages, so the full-page evidence figures carry very
little weight. Evidence detection on full pages is the weak stage.

## Known limitations / follow-ups

- One evidence box can earn marks for two criteria, and both choices of an OR question can be awarded.
- `predict.load_scheme` also reads `attempt` (it skips criteria not marked ATTEMPTED); the module docstring now says so.
- `train_matcher.py`: a missing `proposed` counts as wrong, and a criterion with no evidence can become a
  correct example with an empty reading.
- `features.py:28`: the word "a" in a reading counts as choosing option (a).
- Marks are floats, not exact fractions as the rest of KARMA requires.
- TrOCR-base was fine-tuned on IAM by Microsoft, which is non-commercial; check the licence before any use beyond research.
- Written training rights for the sample booklets are unconfirmed; trained weights are local research only.
- Examiner marks in dark ink survive the mask.
