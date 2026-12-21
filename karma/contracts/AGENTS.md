# karma/contracts: frozen cross-lane interface

Owner: integrator (drskittless).
Agent: integrator; architect for read-only review.

## Owns
- `__init__.py`, `marking.py`, `fake.py`, `scheme_adapter.py`

## Public API
- `MarkRequest`, `MarkResult`, `MarkingService`, `SchemeStep`, `StepAward`, `validate_result`, `from_scheme`, `FakeMarkingService`.

## Depends on
- Pure `karma.marking.scheme` types; no web, database or model dependency.

## Invariants
- Frozen. A change needs a `contract` issue approved by all three team members.
- Exact `Fraction` marks, step totals match, no award exceeds the scheme. Unreadable/unsupported input and OR groups route to the teacher.
- Lane B must catch adapter errors (`ValueError`, `SchemeError` from `from_scheme`) and route to the teacher, never score 0.
- Keep fake and real services on the same contract tests.

## Test
- `uv run --frozen python -m pytest -q tests/contracts`

## Last verified
- 2026-12-22; initial contract freeze.
