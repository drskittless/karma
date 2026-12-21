# karma/contracts: frozen cross-lane interface

Owner lane: Integrator
Agent: integrator; architect for read-only review.

## Owns
- `__init__.py`, `marking.py`, `fake.py`, `scheme_adapter.py`

## Public API
- `MarkRequest`, `MarkResult`, `MarkingService`, `SchemeStep`, `StepAward`, `validate_result`, `from_scheme`.

## Depends on
- Pure `karma.marking.scheme` types; no web, database or model dependency.

## Invariants
- Exact `Fraction` marks, step totals match, no award exceeds the scheme, unreadable/unsupported routes go to teacher and OR groups always route to teacher.
- All contract changes require an integrator-owned issue and approval from all three team members.

## Do / Don't
- Keep fake and real services on the same contract tests. Never make a breaking lane change without a contract PR.

## Test
- `uv run --frozen pytest -q tests/contracts`

## Last verified
- 2026-12-21; initial contract freeze.
