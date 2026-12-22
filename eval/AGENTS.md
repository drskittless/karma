# eval: Evaluation harness (A-5): K5 tolerance, metrics, held-out thresholds, ground-truth loaders, runner and report.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `tolerance.py`, `metrics.py`, `thresholds.py`, `thresholds.json`
- `groundtruth.py`, `harness.py`, `report.py`

## Public API
- `tolerance`: `tolerance(max_marks)`, `within(ai, human, max_marks)`. Marks are `Fraction`; floats raise `TypeError`.
- `metrics`: `wilson_lower`, `cer`, `Outcome`, `outcome_from_result`, `summarise`.
- `thresholds`: `SET_SPLITS`, `split_for`, `team_split`, `select_threshold`, `select_thresholds`, `load_thresholds`, `write_thresholds`.
- `groundtruth`: `GtItem`, `load_marks_csv`, `MAIN_MARKERS`, `select_main_marks`, `primary_marks`, `human_agreement`, `load_scheme`, `discover(root, mode)`; `load_team_questions` and `load_regions` raise `FormatUndefined` (GT-2 formats undefined).
- `harness`: `run(pairs, service, split)` (any `MarkingService`), `evaluate`, `summarise_at`, `main(argv)`: `python -m eval.harness [--final] [--write-thresholds] [--out DIR]`. `build_requests` is pending the `regions.json` format, so a run with data reports `skipped`.
  - The reference human mark is the fixed main marker per paper (W1 Kshitij, W2 Parth, W3 Kshitij; `main_markers=` overrides, e.g. the team set once named). Match is exact and case-sensitive on the stripped name; never sorted order and never `primary`. An empty main mark or a missing main row skips the item (never the second marker's mark). A set with no main marker named yields nothing and a note; a set with no rows by its main marker raises `GroundTruthError`. `human_agreement` compares the main marker with the first other marker in sorted name order, only when both marks are non-empty.
- `report`: `MetricRow`, `build_report`, `to_markdown` (aggregates only; statuses measured, failed, skipped).
- `thresholds.json`: the calibrated confidence threshold per subject and step kind.
  - `status: "uncalibrated"` (or a null/missing threshold) means never auto-mark. Consumers must treat it that way.

## Depends on
- The standard library, `karma.contracts`, `karma.paths`, `karma.marking.scheme` and `karma_web.schemes_io` (pure). `karma.automark` and `karma_ml.factory` are imported lazily, only inside the CLI run path. Never import `research`; nothing in `karma`, `karma_ml` or `karma_web` imports `eval`.
- Data stays in `KARMA_DATA_DIR`: no student text or ground truth in this folder. Per-item detail goes only to `<KARMA_DATA_DIR>/runs/<timestamp>/`; `--out` inside the repo is refused.

## Invariants
- Held-out split: set `cbse-30-2-1-W1` is calibration, `W2` and `W3` are the final test. The team set is split by `sha256("team:"+writer)`, first 40% calibration. Unknown sets or writers raise (fail closed).
- Thresholds are fitted on calibration outcomes only; `select_threshold(s)` raises on any other split.
- Tolerance K5 is 10% of the maximum rounded up to the next 0.5, inclusive. Marks use exact `Fraction`.
- An item is auto at threshold t when eligible (route `auto` at threshold 0) and `confidence >= t`; this mirrors `MathsMarker`.
- `import eval` shadows the builtin only inside a module that imports it by that name.

- Calibration mode never opens a test-split set; `--final` reads thresholds.json (error if uncalibrated) and never writes it. A metric with no data is `skipped` with a reason, never invented.
- An exception in one item makes it ineligible (counted in errors); it never stops the run.

## Test
- `uv run --frozen python -m pytest -q tests/engine -k eval`

## Last verified
- 2026-12-22; owners and public API checked against code.
