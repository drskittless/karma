# frontend/src: Frontend source code.

Owner: Lane B (parthmehrotra-py).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `index.css`, `main.tsx`, `__tests__/`, `components/`, `lib/`, `pages/`

## Public API
- None at this level; see `lib/AGENTS.md` for the shared API/auth helpers.

## Depends on
- Backend JSON API via `lib/api.ts`.

## Invariants
- Keep JSON names and permission identifiers aligned with the backend.

## Test
- `cd frontend; npm run typecheck; npm test`

## Last verified
- 2026-12-22; owner checked against ownership list.
