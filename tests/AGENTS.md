# tests: Backend tests and shared test fixtures.

Owner lane: Lane A/B by file; integrator owns shared and cross-lane files
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Owns: `conftest.py`, `test_acceptance.py`, `test_autoscore.py`, `test_config_limits.py`, `test_documents.py`, `test_exam_reader.py`, `test_latex_linear.py`, `test_markers.py`, `test_maths_limits.py`, `test_maths_stage.py`, `test_paths.py`, `test_recognizers_lines.py`, `test_roles_workflow.py`, `test_route_inventory.py`, `test_scheme_marks.py`, `test_scoring.py`, `test_spa.py`, `test_texteller_reader.py`, `test_web_api.py`, `golden/`

## Public API
- Only symbols imported by another package or routes are public; preserve existing names unless the contract is approved to change.

## Depends on
- Follow imports already present in this folder. `karma/` stays independent of web, model and research packages.

## Invariants
- Synthetic data and scratch databases only. Tests must not require private models unless explicitly gated.

- Integrator owns `conftest.py`, `test_maths_stage.py` and `test_texteller_reader.py` because they cross lane boundaries.
## Do / Don't
- Do keep changes small and follow `docs/team/COLLABORATION.md`.
- Don't add private data, credentials, model weights or local absolute paths.
- Add or update tests for behavior changes.

## Test
- Run the narrowest relevant test, then `scripts/check.ps1` or `scripts/check.sh`.

## Last verified
- 2026-12-21; initial team setup from Phase 1 tree.
