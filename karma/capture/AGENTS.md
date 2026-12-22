# karma/capture: Booklet capture and page reconciliation.

Owner: Lane B (parthmehrotra-py).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `reconcile.py`

## Public API
- `reconcile`, `BookletCapture`, `Discrepancy`, `Kind`, `ReleaseBlocked`.

## Depends on
- `karma.audit`, `karma.domain`. Never import web, ML or research packages.

## Invariants
- Discrepancies block release. Rescans supersede old pages and invalidate dependent marks.
- Adding a page clears release. A manifest with a nonpositive expected page count blocks release.

## Test
- `uv run --frozen python -m pytest -q tests/test_acceptance.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
