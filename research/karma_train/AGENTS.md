# research/karma_train: CPU training of the region detector and criterion matcher, plus a mark predictor.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `config.py`, `decide.py`, `build_dataset.py`, `train_detector.py`, `readers.py`, `extract_readings.py`, `features.py`, `train_matcher.py`, `predict.py`, `README.md`, `requirements.txt`

## Public API
- None; run as modules (`python -m research.karma_train.<module>`), see `README.md`.

## Depends on
- Its own `requirements.txt` (torch/torchvision CPU, transformers, onnxruntime, scikit-learn, ...); not imported by production.

## Invariants
- Code only in git. Data, rendered pages, OCR readings, weights and runs live under `<KARMA_DATA_DIR>/karma_train` (`karma/paths.py`); `config.py` resolves paths lazily, creates no folder on import, and `ensure_dir`/`out_file` refuse any path inside the repo checkout.
- No automatic zero: a criterion with no box, an empty reading or an unclear match goes to `TEACHER_REVIEW` with marks `None` (`decide.py`).
- Training on student booklets is paused until the integrator confirms permission.
- Split by whole booklet; never feed the annotated PDF to a model; blank examiner/adjudicated is unknown, never zero.
- `features.py` is shared by training and prediction; change both sides together and retrain.
- Every predicted mark is a proposal for teacher review.

## Test
- Unit tests with fakes: `research/tests/test_karma_train.py` (no models, no data). Smoke runs need real data and are paused: do not run them on student booklets.

## Last verified
- 2026-12-23; paths, decision rules and unit tests checked after review; pipeline not re-run since.
