# karma_ml/hwr: Handwriting and maths reader implementations.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `recognizers.py`

## Public API
- `PPOCRv5`, `TexTellerLines`, `Reading`, `page_text`, `check_files`, `verify_model_files`, `refuse_unlisted_files`, `ModelFilesInvalid`.

## Depends on
- `karma.paths`; optional model runtimes imported lazily.

## Invariants
- Resolve models via `karma/paths.py`; never place weights here.

## Test
- `uv run --frozen python -m pytest -q tests/test_recognizers_lines.py tests/test_texteller_reader.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
