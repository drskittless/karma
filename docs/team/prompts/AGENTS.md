# docs/team/prompts: Final lane handout prompts.

Owner lane: Integrator
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `LANE_A.md`, `LANE_B.md`, `README.md`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Keep issue references current. Lane A uses Claude Code; Lane B uses Codex.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
