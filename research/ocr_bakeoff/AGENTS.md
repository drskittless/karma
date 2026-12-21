# research/ocr_bakeoff: OCR candidate evaluation.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `candidates.py`, `make_pages.py`, `run.py`, `score.py`

## Public API
- `score`: `align`, `auroc`, `equation_truth`, `equivalent`, `normalise` (imported by research tests).

## Depends on
- Optional research dependencies from `research/requirements.txt`.

## Invariants
- Record data source and exact metrics; no claims beyond observed measurements.

## Test
- `PYTHONPATH=. uv run --frozen python -m pytest -q research/tests/test_ocr_bakeoff.py`

## Last verified
- 2026-12-22; owner and exports checked against code.
