# research: Experiments, benchmarks and evaluation research.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `fetch_research_data.sh`, `README.md`, `requirements.txt`, `booklet_marker/`, `hwr/`, `karma_train/`, `layout/`, `ocr_bakeoff/`, `tests/`, `theory/`

## Public API
- None; experiments only.

## Depends on
- May import `karma`, `karma_ml`, `karma_web`; nothing production imports this tree.

## Invariants
- Use synthetic or licensed data only. Research tests are outside default pytest; report model-gated results as skipped unless actually run.

## Test
- `PYTHONPATH=. uv run --frozen python -m pytest -q research/tests` (PowerShell: `$env:PYTHONPATH='.'` first)

## Last verified
- 2026-12-22; owner and imports checked against code.
