# frontend/src/lib: Typed API, auth and display helpers.

Owner: Lane B (parthmehrotra-py).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `api.ts`, `auth.tsx`, `format.ts`, `mode.ts`

## Public API
- `api.ts`: `api`, `session`, `opId`, `ApiError` and response types.
- `auth.tsx`: `AuthProvider`, `useAuth`, `can`, `ROLE_LABEL`.
- `format.ts`: `marks`, `stepMarks`, `questionMarkText`, `pct`, `STATE_LABEL`, `STATE_STYLE`, `DECISION_LABEL`.
- `mode.ts`: `demoMode`, `useDemoMode`.

## Depends on
- Backend JSON API only.

## Invariants
- All fetches go through `api.ts`; tokens stay in sessionStorage.
- `Workspace.automation` contains active automatic evidence and measured service time for recorded runs. Older or untimed runs have no duration. `automation.marking` lists questions still being auto-marked.
- Mark strings stay exact; never convert to float for logic. Update `PERMS` whenever backend permissions change.

## Test
- `cd frontend; npm test`

## Last verified
- 2026-12-22; owner and exports checked against code.
