# research/karma_train: CPU training of the region detector and criterion matcher, plus a mark predictor.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `config.py`, `build_dataset.py`, `train_detector.py`, `readers.py`, `extract_readings.py`, `features.py`, `train_matcher.py`, `predict.py`, `README.md`, `requirements.txt`

## Public API
- None; run as modules (`python -m research.karma_train.<module>`), see `README.md`.

## Depends on
- Its own `requirements.txt` (torch/torchvision CPU, transformers, onnxruntime, scikit-learn, ...); not imported by production.

## Invariants
- Code only in git. Data, rendered pages, OCR readings, weights and runs live under `KARMA_TRAIN_ROOT` (default `D:\KARMA_TRAIN`), outside OneDrive.
- Split by whole booklet; never feed the annotated PDF to a model; blank examiner/adjudicated is unknown, never zero.
- `features.py` is shared by training and prediction; change both sides together and retrain.
- Every predicted mark is a proposal for teacher review.

## Test
- No automated tests yet; smoke: `train_detector --max-iters 2`, then `predict --booklet <folder>`.

## Last verified
- 2026-12-23; modules run end to end on the local 12-booklet sample.
