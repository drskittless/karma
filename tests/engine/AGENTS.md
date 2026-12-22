# tests/engine: Lane A engine tests.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `test_maths_audit.py`, `test_maths_marker.py`, `test_maths_marker_contract.py`,
  `test_maths_factory.py` (reader plumbing, no models), `test_maths_marker_models.py` (real TexTeller; needs `KARMA_RUN_MODELS=1`),
  `test_prose_prompt.py` (prompt, schema, sanitising, instruction detection), `test_prose_spans.py` (quote verification),
  `test_prose_marker.py` (Theory/EnglishMarker with fake LLM and reader, injection, threshold sweep, contract run)
- `test_eval_tolerance.py`, `test_eval_thresholds.py` (eval harness: tolerance, metrics, held-out threshold selection)

## Public API
- None; tests only.

## Depends on
- `karma.scoring.maths`, `karma.automark`, `karma_ml.factory`, `eval`; the contract test runs `tests/contracts` in a subprocess.

## Invariants
- Synthetic inputs only. Unsupported or undecidable maths must yield REFER.

## Test
- `uv run --frozen python -m pytest -q tests/engine`

## Last verified
- 2026-12-22; owners checked against folder contents.
