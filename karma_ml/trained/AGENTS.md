# karma_ml/trained: Loader for the trained karma_train detectors (trial models, issue #63).

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `loader.py`

## Public API
- `TrainedModels(folder=None, threads=None)`: the Answer Sheet Tester's `Models`. `folder` is a karma-data clone, else `KARMA_TRAINED_DIR`; never hard-coded.
  - `problem(kind)`: `""` when usable, else the reason. Cheap: no hashing; it repeats a failed checksum or load until the file changes.
  - `load(kind)`: `kind` is `"region"` or `"evidence"`; checks the SHA-256 against `weights/MANIFEST.tsv`, then `torch.load(weights_only=True)`; returns a `Detector`. Raises `ModelUnavailable` with the reason.
- `Detector.find(rgb, regions=None) -> list[Found]`: `rgb` is an upright 150-DPI page, HxWx3 uint8. Region boxes come in reading order; evidence needs the answer boxes (page pixels) and sets `Found.parent` to the index of the answer it lies in. `Detector.threshold` defaults to `THRESHOLDS`.
- `Found(box, score, parent)`: `box` is x0, y0, x1, y1 in page pixels; `score` is the model's own score, not an accuracy.
- `mask_examiner_ink`, `region_crop`, `read_manifest`, `ModelUnavailable`, `KINDS`, `THRESHOLDS`, `REGION_PAD`, `RENDER_DPI`, `ENV`.

## Depends on
- numpy, opencv; torch and torchvision (the `models` extra) only inside `load` and `find`. Never import `karma_web` or `research`.

## Invariants
- Trial models only: written training rights are unconfirmed (K27). Never trained on MAT-03 (D23).
- A weights file is opened only after its SHA-256 matches its own line in `weights/MANIFEST.tsv`, and only with `weights_only=True`; the checkpoint's `meta` must name the right task, architecture, 150 DPI, 12 px padding and masked examiner ink.
- Page preparation matches research/karma_train exactly: examiner ink masked (`preprocess.py`), 12 px padded region crops clipped to the page, crops under 16 px skipped, duplicate evidence across overlapping regions removed with NMS 0.5 (`detect.py`). Change both or neither.
- Each `load` builds one detector and caches nothing, so the first can be freed before the second loads.
- The matcher is not here: the web app must not load a `.joblib` file; it will come as JSON.

## Test
- `uv run --frozen python -m pytest -q tests/test_trained_loader.py`

## Last verified
- 2026-12-24; checked against the uploaded karma-data weights (both load and find boxes).
