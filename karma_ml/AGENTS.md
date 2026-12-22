# karma_ml: Runtime local model readers.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `factory.py`, `hwr/`

## Public API
- Via `hwr/recognizers.py`; see `hwr/AGENTS.md`.
- `factory.py`: `TexTellerReader`, `maths_marker()`. The only place real readers are wired to `karma/automark`; importing it loads no model.

## Depends on
- `karma.paths` for model locations; `karma.automark` (factory only). Never import `karma_web` or `research`.

## Invariants
- CPU only, lazy imports, verify manifest hashes before loading, degrade safely when models are unavailable.
- Preserve monkeypatch points `DATA`, `MODELS_ROOT`, and `MANIFEST` used by reader tests. Thread count comes from `KARMA_HWR_THREADS`.

## Test
- `uv run --frozen python -m pytest -q tests/test_recognizers_lines.py tests/test_texteller_reader.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
