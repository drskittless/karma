# tests/golden: Generated API, permission and route snapshots.

Owner lane: Lane B
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Data only; do not hand-edit generated snapshots or assets.

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Data only: regenerate intentionally with the documented golden-update flow; do not hand-edit.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- - Regenerate from source using the documented command and review the diff.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
