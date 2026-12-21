# karma/capture: Booklet capture and page reconciliation.

Owner lane: Lane B
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `__init__.py`, `reconcile.py`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Discrepancies block release. Rescans supersede old pages and invalidate dependent marks.

- Deferred release/rescan findings are listed in `docs/product/audit/A2_CORE_LOGIC_CORRECTNESS.md`; fix only under an owned Lane B issue.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
