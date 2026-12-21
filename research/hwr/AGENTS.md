# research/hwr: Handwriting research benchmarks.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `benchmark.py`, `make_hwr_smoke.py`, `metrics.py`, `trocr.py`

## Public API
- None; run as scripts.

## Depends on
- Optional research dependencies from `research/requirements.txt`.

## Invariants
- Keep experiments and optional dependencies out of production.

## Test
- `PYTHONPATH=. uv run --frozen python -m pytest -q research/tests`

## Last verified
- 2026-12-22; owner checked against ownership list.
