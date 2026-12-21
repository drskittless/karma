# research/layout: Document layout model experiments.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `export_onnx.py`, `train_doclaynet.py`

## Public API
- None; run as scripts.

## Depends on
- Optional research dependencies from `research/requirements.txt`.

## Invariants
- Research outputs do not enter production without measured validation.

## Test
- No dedicated tests; `PYTHONPATH=. uv run --frozen python -m pytest -q research/tests` covers the rest of research.

## Last verified
- 2026-12-22; owner checked against ownership list.
