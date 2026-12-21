# research: Experiments, benchmarks and evaluation research.

Owner lane: Lane A
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `__init__.py`, `fetch_research_data.sh`, `README.md`, `requirements.txt`, `hwr/`, `layout/`, `ocr_bakeoff/`, `tests/`, `theory/`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Production packages must not import this tree. Use synthetic or licensed data only.

- Research tests are outside default pytest; report model-gated results as skipped unless actually run.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
