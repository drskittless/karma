# frontend: React, React Router, Vite and TypeScript SPA.

Owner: Lane B (parthmehrotra-py), except `package.json` and `package-lock.json` (integrator, drskittless).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Lane B: `.gitignore`, `index.html`, `tsconfig.json`, `vite.config.ts`, `src/`
- Integrator: `package-lock.json`, `package.json`

## Public API
- None; the SPA is served by `karma_web/spa.py`.

## Depends on
- JSON API in `karma_web/routers/`; Vite proxies `/api`.

## Invariants
- API calls go through `src/lib/api.ts`. Server permissions are authoritative; UI visibility is not authorization.
- `src/lib/auth.tsx` permissions mirror `karma/access.py`. Keep existing examiner/reviewer JSON keys until an approved API rename.

## Test
- `cd frontend; npm run typecheck; npm test`

## Last verified
- 2026-12-22; owners checked against ownership list.
