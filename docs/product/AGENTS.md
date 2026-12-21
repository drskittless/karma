# docs/product: Product requirements, research and Phase 1 record.

Owner lane: Integrator
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `00_PROJECT_OVERVIEW.md`, `01_WORKFLOW.md`, `02_STATUS_AND_STATS.md`, `03_ROADMAP.md`, `04_DECISIONS.md`, `PHASE1_RESULT.md`, `audit/`, `research/`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Preserve source meaning. Treat measurements as historical and label any new values as measured, failed or skipped.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
