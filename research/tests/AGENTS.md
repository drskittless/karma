# research/tests: Research-only tests.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `test_bakeoff_links.py`, `test_booklet_marker.py`, `test_karma_train.py`, `test_model_files.py`, `test_ocr_bakeoff.py`, `test_theory.py`

## Public API
- None.

## Depends on
- `research/` packages plus `karma.scoring` and `karma_ml.hwr`; `test_model_files.py` uses `scripts/check_forbidden_files.py`.

## Invariants
- Run separately from backend pytest; model tests need explicit local opt-in (`KARMA_RUN_MODELS=1`).

## Test
- `PYTHONPATH=. uv run --frozen python -m pytest -q research/tests`

## Last verified
- 2026-12-22; owner and imports checked against code.
