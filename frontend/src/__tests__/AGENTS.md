# frontend/src/__tests__: Vitest and Testing Library frontend tests.

Owner: Lane B (parthmehrotra-py).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `automation.test.tsx`, `documents.test.tsx`, `fixtures.ts`, `login.test.tsx`, `review.test.tsx`, `roles.test.tsx`, `setup.ts`, `tester.test.tsx`, `try.test.tsx`, `ui.test.tsx`

## Public API
- None; `fixtures.ts` and `setup.ts` are shared by the tests here.

## Depends on
- `../components/`, `../pages/`, `../lib/`.

## Invariants
- Synthetic data only; deterministic tests; update with UI behavior.

## Test
- `cd frontend; npm test`

## Last verified
- 2026-12-22; owner checked against ownership list.
