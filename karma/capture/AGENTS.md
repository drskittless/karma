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
- Deferred release/rescan findings are in `docs/product/audit/A2_CORE_LOGIC_CORRECTNESS.md`; fix only under an owned Lane B issue.

## Test
- `uv run --frozen python -m pytest -q tests/test_acceptance.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
