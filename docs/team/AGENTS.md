# docs/team: Team ownership, collaboration and onboarding.

Owner lane: Integrator
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `COLLABORATION.md`, `GAP_REVIEW.md`, `ONBOARDING.md`, `OWNERSHIP.md`, `PHASE2_SPLIT.md`, `SETUP_SECURITY_REVIEW.md`, `TEAM_SETUP_PLAN.md`, `handoffs/`, `prompts/`, `requests/`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- These are the current team rules. Keep paths aligned with OWNERSHIP and frozen contract.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
