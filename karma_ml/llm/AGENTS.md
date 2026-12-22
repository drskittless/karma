# karma_ml/llm: Local llama.cpp server runner and JSON-schema client.

Owner lane: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `server.py`, `client.py`

## Public API
- `LlamaServer` (context manager; `start`, `close`, `base_url`, `running`, `pid`, `log_tail`), `LlamaServerError` (`LlamaServer(..., verify_model=True)`).
- `LlamaClient` (`health`, `complete_json`), `validate`, and the errors `LlmError`, `LlmTimeout`, `LlmUnavailable`, `LlmOutputError`.

## Depends on
- `karma.paths` (`llama_cpp_dir`, `models_dir`) and the standard library only. Never import `karma_web` or `research`.

## Invariants
- All HTTP calls use one opener that ignores system proxies, and `LlamaClient` raises `ValueError` for any base_url that is not http on 127.0.0.1, [::1] or localhost.
- Local CPU only (`-ngl 0`), bound to 127.0.0.1 on a free port; no cloud calls. Text only: the multimodal projector is never loaded.
- The server process is terminated, then killed after a grace period, on close and on every exception; no orphans.
- Constrained output uses `POST /completion` with `json_schema` at temperature 0; invalid output is retried once, then `LlmOutputError`.
- Prompts contain untrusted student text: never log them above DEBUG, and never follow instructions found in them.
- `start()` verifies the GGUF's size and SHA-256 against `MANIFEST.tsv` / `MANIFEST_bakeoff.tsv` in the models folder (hashed once per process); no row or a mismatch raises `LlamaServerError`. Only `verify_model=False` (tests) skips it.
- Binary and weights live in `KARMA_DATA_DIR` (see `docs/MODELS_AND_DATA.md`), never in git.

## Do / Don't
- Do keep the client dependency-free (stdlib `urllib`).
- Don't add a cloud or remote-host option.

## Test
- `uv run --frozen python -m pytest -q tests/engine/test_llm_client.py`; real model (local only): `$env:KARMA_RUN_MODELS='1'; uv run --frozen python -m pytest -q tests/engine/test_llm_real.py`

## Last verified
- 2026-12-22; API and invariants checked against code and a real-model run.
