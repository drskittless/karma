# scripts/groundtruth: Command-line validation of ground-truth files.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `validate.py`: checks a K26 data package folder (`package.json`, `scheme.json`, `marks.csv`, `regions.json`, optional `marks_second.csv`, script PDFs; marks, regions, scripts and scheme must agree), the `packages` folder holding several, or one file; prints counts per package (scripts per split, marked, blank, no agreed mark, double-marked) and row-numbered errors.

## Public API
- `python scripts/groundtruth/validate.py [path]`: exit 0 valid, 1 invalid, 2 nothing to validate.
- It reads every script's rows (both splits), so run it on your own data, not as part of a calibration run.

## Depends on
- `eval.groundtruth` (loaders), `eval.thresholds.script_split` and `karma_web.schemes_io` through it. Format: `docs/team/PHASE2_SPLIT.md` section 3.

## Invariants
- Read-only: never writes, and never prints student text or per-item marks.
- Ground truth lives in `KARMA_DATA_DIR/groundtruth/packages/<package>/`, never in the repo.

## Test
- `uv run --frozen python -m pytest -q tests/engine/test_eval_groundtruth.py`

## Last verified
- 2026-12-23; owners and public API checked against code.
