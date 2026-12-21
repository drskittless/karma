# karma/fixtures: Synthetic schemes and booklet fixtures.

Owner: integrator (drskittless).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `q21a.py`, `synthetic.py`

## Public API
- `q21a.scheme`; `synthetic.SET_ID`, `checksum`, `manifest`, `page`, `pages`.

## Depends on
- `karma.domain`, `karma.marking.scheme`.

## Invariants
- Synthetic data only.
- Changing `q21a` affects many tests and demo seeding; run the full suite for approved fixture changes.

## Test
- `uv run --frozen python -m pytest -q tests/test_acceptance.py tests/test_scoring.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
