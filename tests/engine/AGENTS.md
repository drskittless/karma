# tests/engine: Lane A engine tests.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `test_maths_audit.py`

## Public API
- None; tests only.

## Depends on
- `karma.scoring.maths`.

## Invariants
- Synthetic inputs only. Unsupported or undecidable maths must yield REFER.

## Test
- `uv run --frozen python -m pytest -q tests/engine`

## Last verified
- 2026-12-22; owners checked against folder contents.
