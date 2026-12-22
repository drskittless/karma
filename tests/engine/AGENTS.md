# tests/engine: Engine and local-LLM tests.

Owner lane: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `test_llm_client.py`, `test_llm_real.py`

## Public API
- None; tests only.

## Depends on
- `karma_ml.llm`. Real-model tests also need the llama.cpp build and GGUF in `KARMA_DATA_DIR`.

## Invariants
- Default runs use a fake HTTP server and a fake executable, never real models. Real-model tests run only with `KARMA_RUN_MODELS=1`.

## Do / Don't
- Do leave no stray `llama-server` process after a test.
- Don't put data, weights or local absolute paths in tests.

## Test
- `uv run --frozen python -m pytest -q tests/engine`

## Last verified
- 2026-12-22; files checked against the folder.
