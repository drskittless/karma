# frontend: React, React Router, Vite and TypeScript SPA.

Owner lane: Lane B
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `.gitignore`, `index.html`, `package-lock.json`, `package.json`, `tsconfig.json`, `vite.config.ts`, `src/`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- API calls go through src/lib/api.ts. Server permissions are authoritative; UI visibility is not authorization.

- `src/lib/auth.tsx` permissions mirror `karma/access.py`. Keep existing examiner/reviewer JSON keys until an approved API rename; Vite proxies `/api`.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
