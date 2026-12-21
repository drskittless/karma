# karma/scoring: Bounded maths verification, LaTeX conversion and hidden proposals.

Owner lane: Lane A
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `__init__.py`, `latex.py`, `maths.py`, `shadow.py`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Never eval student text. Unsupported or ambiguous inputs refer; proposals do not change official marks.

- Deferred parser findings are listed in `docs/product/audit/A2_CORE_LOGIC_CORRECTNESS.md`; unsupported values must return REFER.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
