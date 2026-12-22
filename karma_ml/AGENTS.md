# karma_ml: Runtime local model readers.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `hwr/`, `llm/` (llama.cpp server runner and JSON-schema client; see `llm/AGENTS.md`)

## Public API
- Via `hwr/recognizers.py`; see `hwr/AGENTS.md`.
- Via `llm/`: `LlamaServer`, `LlamaClient`; see `llm/AGENTS.md`.

## Depends on
- `karma.paths` for model locations. Never import `karma_web` or `research`.

## Invariants
- CPU only, lazy imports, verify manifest hashes before loading, degrade safely when models are unavailable.
- LLM client: system proxies are ignored (no `HTTP_PROXY` use) and `LlamaClient` accepts only loopback http URLs (127.0.0.1, [::1], localhost), so student text never leaves the machine.
- Preserve monkeypatch points `DATA`, `MODELS_ROOT`, and `MANIFEST` used by reader tests. Thread count comes from `KARMA_HWR_THREADS`.

## Test
- `uv run --frozen python -m pytest -q tests/test_recognizers_lines.py tests/test_texteller_reader.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
