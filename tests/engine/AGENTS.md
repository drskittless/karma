# tests/engine: Lane A engine tests.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `test_choice_marker.py`, `test_maths_audit.py`, `test_maths_marker.py`, `test_maths_marker_contract.py`

## Public API
- None; tests only.

## Depends on
- `karma.scoring.maths`, `karma.automark`; the contract test runs `tests/contracts` in a subprocess.

## Invariants
- Synthetic inputs only. Unsupported or undecidable maths must yield REFER.

## Test
- `uv run --frozen python -m pytest -q tests/engine`

## Last verified
- 2026-12-22; owners checked against folder contents.
