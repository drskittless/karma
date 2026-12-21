# karma_web/routers: FastAPI routes grouped by domain.

Owner lane: Lane B
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `__init__.py`, `auth.py`, `capture.py`, `documents.py`, `exams.py`, `machine.py`, `marking.py`, `results.py`, `schemes.py`, `system.py`, `users.py`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Use permission dependencies and exam-scoped guards. Route/OpenAPI changes require reviewed golden updates.

- Keep handler names stable because they define OpenAPI operation IDs. Preserve router inclusion order and mount the SPA catch-all last.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
