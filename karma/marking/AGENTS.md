# karma/marking: Signed schemes, workspace operations and totals.

Owner lane: Lane B
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `__init__.py`, `scheme.py`, `totals.py`, `workspace.py`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Marks are exact ticks/Fractions; OR choices are not silently maximized; op IDs are idempotent.

- Preserve `review()`/`sign()` compatibility for legacy stored schemes. A stale expected revision fails instead of overwriting.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
