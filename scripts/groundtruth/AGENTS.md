# scripts/groundtruth: Command-line validation of ground-truth files.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `validate.py`: checks a `marks.csv`, a `scheme.json`, or a set folder holding both; prints counts, errors and notes (items skipped because a set has no named main marker, or the main marker's mark is empty or missing).

## Public API
- `python scripts/groundtruth/validate.py [path]`: exit 0 valid, 1 invalid, 2 nothing to validate.

## Depends on
- `eval.groundtruth` (loaders) and `karma_web.schemes_io` through it. Format: `docs/team/PHASE2_SPLIT.md` section 3.

## Invariants
- Read-only: never writes, and never prints student text or per-item marks.
- Ground truth lives in `KARMA_DATA_DIR/groundtruth`, never in the repo.

## Test
- `uv run --frozen python -m pytest -q tests/engine/test_eval_groundtruth.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
