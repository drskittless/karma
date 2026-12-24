# tests/engine: Lane A engine and local-LLM tests.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `test_choice_marker.py`, `test_maths_audit.py`, `test_maths_marker.py`, `test_maths_marker_contract.py`,
  `test_maths_factory.py` (reader plumbing, no models), `test_maths_marker_models.py` (real TexTeller; needs `KARMA_RUN_MODELS=1`),
  `test_prose_prompt.py` (prompt, schema, sanitising, instruction detection), `test_prose_spans.py` (quote verification),
  `test_prose_marker.py` (Theory/EnglishMarker with fake LLM and reader, injection, threshold sweep, contract run)
- `test_eval_tolerance.py`, `test_eval_thresholds.py`, `test_eval_groundtruth.py`, `test_eval_harness.py`, `test_eval_report.py`
  (eval harness: tolerance, metrics, the K26 script split, package loaders and `scripts/groundtruth/validate.py`, request building from synthetic packages, runner and CLI, report)
- `gt_helpers.py`: the `make_package` fixture (imported into the eval test modules; no conftest here) and helpers that build a synthetic K26 package (tiny PDFs, scheme, marks, regions) in `tmp_path`
- `test_llm_client.py`, `test_llm_real.py` (real model; needs `KARMA_RUN_MODELS=1`)
- `test_trained_loader.py` (karma_ml.trained: checksums, weights_only, reasons, ink mask, crops, NMS; tiny untrained checkpoints), `test_trained_models_real.py` (real karma-data weights; needs `KARMA_RUN_MODELS=1` and `KARMA_TRAINED_DIR`)

## Public API
- None; tests only.

## Depends on
- `karma.scoring.maths`, `karma.automark`, `karma_ml.factory`, `eval`; the contract test runs `tests/contracts` in a subprocess.
- `karma_ml.llm`. Real-model tests also need the llama.cpp build and GGUF in `KARMA_DATA_DIR`.

## Invariants
- Synthetic inputs only; eval tests build their packages in `tmp_path` with fake services, no real student data, network or models. Unsupported or undecidable maths must yield REFER.
- Default LLM runs use a fake HTTP server and a fake executable, never real models. Real-model tests run only with `KARMA_RUN_MODELS=1`.

## Do / Don't
- Do leave no stray `llama-server` process after a test.
- Don't put data, weights or local absolute paths in tests.

## Test
- `uv run --frozen python -m pytest -q tests/engine`

## Last verified
- 2026-12-23; owners checked against folder contents.
