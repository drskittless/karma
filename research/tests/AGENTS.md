# research/tests: Research-only tests.

Owner lane: Lane A
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `test_bakeoff_links.py`, `test_ocr_bakeoff.py`, `test_theory.py`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Run separately from backend pytest; model tests require explicit local opt-in.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
