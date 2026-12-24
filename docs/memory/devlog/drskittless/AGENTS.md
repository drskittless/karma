# docs/memory/devlog/drskittless: Integrator session notes.

Owner lane: Integrator
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `README.md`, `2026-12-22-compare.md`, `2026-12-22-connect.md`, `2026-12-22-fractions.md`, `2026-12-22-later-lines.md`, `2026-12-22-suggested-marks.md`, `2026-12-22-try-page.md`, `2026-12-22-units.md`, `2026-12-22.md`, `2026-12-23-low-confidence.md`, `2026-12-24-accuracy-numbers.md`, `2026-12-24-english-and-steps.md`, `2026-12-24-rename-rubrica.md`, `2026-12-24-same-answer.md`, `2026-12-24-sheet-tester.md`, `2026-12-24-trained-models.md`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Record done, next and gotchas.

## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
