# eval: Evaluation harness (A-5): K5 tolerance, metrics and held-out threshold selection.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `tolerance.py`, `metrics.py`, `thresholds.py`, `thresholds.json`
- Coming in A-5b: `harness.py`, `report.py`, `groundtruth.py`.

## Public API
- `tolerance`: `tolerance(max_marks)`, `within(ai, human, max_marks)`. Marks are `Fraction`; floats raise `TypeError`.
- `metrics`: `wilson_lower`, `cer`, `Outcome`, `outcome_from_result`, `summarise`.
- `thresholds`: `SET_SPLITS`, `split_for`, `team_split`, `select_threshold`, `select_thresholds`, `load_thresholds`, `write_thresholds`.
- `thresholds.json`: the calibrated confidence threshold per subject and step kind.
  - `status: "uncalibrated"` (or a null/missing threshold) means never auto-mark. Consumers must treat it that way.

## Depends on
- The standard library and `karma.contracts` only. Never import `research` or `karma_ml`; nothing in `karma`, `karma_ml` or `karma_web` imports `eval`.
- Data stays in `KARMA_DATA_DIR`: no student text or ground truth in this folder.

## Invariants
- Held-out split: set `cbse-30-2-1-W1` is calibration, `W2` and `W3` are the final test. The team set is split by `sha256("team:"+writer)`, first 40% calibration. Unknown sets or writers raise (fail closed).
- Thresholds are fitted on calibration outcomes only; `select_threshold(s)` raises on any other split.
- Tolerance K5 is 10% of the maximum rounded up to the next 0.5, inclusive. Marks use exact `Fraction`.
- An item is auto at threshold t when eligible (route `auto` at threshold 0) and `confidence >= t`; this mirrors `MathsMarker`.
- `import eval` shadows the builtin only inside a module that imports it by that name.

## Test
- `uv run --frozen python -m pytest -q tests/engine/test_eval_tolerance.py tests/engine/test_eval_thresholds.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
