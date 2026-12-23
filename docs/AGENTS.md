# docs: Repository documentation.

Owner lane: Integrator
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `API.md`, `ARCHITECTURE.md`, `DATABASE.md`, `DECISIONS.md`, `DEVELOPMENT.md`, `MODELS_AND_DATA.md`, `README.md`, `memory/`, `product/`, `team/`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Keep the document worker mode and queue schema in sync across ARCHITECTURE.md, DATABASE.md and DEVELOPMENT.md.
- Keep docs in product, team and memory locations. Product records decisions and historical facts; team docs define current collaboration rules.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
