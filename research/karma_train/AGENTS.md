# research/karma_train: CPU training of the region detector and criterion matcher, plus a mark predictor.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `config.py`, `decide.py`, `preprocess.py`, `build_dataset.py`, `train_detector.py`, `detect.py`, `eval_two_stage.py`, `readers.py`, `extract_readings.py`, `features.py`, `train_matcher.py`, `predict.py`, `README.md`, `requirements.txt`, `.gitignore`

## Public API
- None; run as modules (`python -m research.karma_train.<module>`), see `README.md`.

## Depends on
- Its own `requirements.txt` (torch/torchvision CPU, transformers, onnxruntime, scikit-learn, ...); not imported by production.

## Invariants
- Code only in git. Data, rendered pages, OCR readings, weights and runs live under `<KARMA_DATA_DIR>/karma_train` (`karma/paths.py`); `config.py` resolves paths lazily, creates no folder on import, and `ensure_dir`/`out_file` refuse any path inside the repo checkout.
- No automatic zero: a criterion with no box, an empty reading or an unclear match goes to `TEACHER_REVIEW` with marks `None` (`decide.py`).
- Trial runs only: numbers are a trial run, not results; weights are local research only (training rights for the sample are unconfirmed). Booklets in `config.EXCLUDE` (MAT-03) are never used.
- Examiner ink is masked (`preprocess.py`) on every page in training and prediction; pages are rendered upright as in the review PDF, which is geometry only and never model input.
- Evidence is trained only inside answer regions that hold labelled evidence; unlabelled regions are never background.
- Split by whole booklet; never feed the annotated PDF to a model; blank examiner/adjudicated is unknown, never zero.
- `features.py` is shared by training and prediction; change both sides together and retrain.
- Every predicted mark is a proposal for teacher review.

## Test
- Unit tests with fakes: `research/tests/test_karma_train.py` (no models, no data). Train one detector at a time with `--batch 1` (memory).

## Last verified
- 2026-12-24; two-stage detector, masking, rotation fix and exclusion added with unit tests; trial-run numbers in `README.md`.
