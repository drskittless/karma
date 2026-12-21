# docs/memory/decisions: One-file-per-decision memory.

Owner lane: Anyone by PR
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `K###-slug.md` (one file per decision); the generated index is `../DECISIONS.md`.

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Do not hand-edit generated DECISIONS.md. Add one K### file and regenerate the index.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
