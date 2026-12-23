# karma/marking: Signed schemes, workspace operations and totals.

Owner: Lane B (parthmehrotra-py).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `scheme.py`, `totals.py`, `workspace.py`

## Public API
- `scheme`: `Scheme`, `Question`, `Option`, `Step`, `ChoiceRule`, `Status`, `SchemeError`.
- `totals`: `compute`, `BookletResult`, `QuestionResult`.
- `workspace`: `Workspace`, `Decision`, `StepMark`, `Conflict`.

## Depends on
- `karma.audit`, `karma.domain`. Never import web, ML or research packages.

## Invariants
- Marks are exact ticks/Fractions; OR choices are not silently maximized; op IDs are idempotent.
- Preserve `review()`/`sign()` compatibility for legacy stored schemes. A stale expected revision fails instead of overwriting.
- Auto-mark (B-4) stores the returned MarkResult in the op payload (Fractions as strings, without timings_ms); replay applies the recorded payload and never calls MarkingService.
- Region changes invalidate automatic marks and refer the question. Teacher-entered decisions and existing referrals are preserved.

## Test
- `uv run --frozen python -m pytest -q tests/test_acceptance.py tests/test_scheme_marks.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
