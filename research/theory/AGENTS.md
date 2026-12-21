# research/theory: Theory scoring experiments.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `eval_nli.py`, `onnx_models.py`, `scoring_theory.py`, `theory_eval_seed.tsv`

## Public API
- `scoring_theory`: `RubricPoint`, `ThresholdProfile`, `Verdict`, `assess`, `clean` (imported by research tests).

## Depends on
- Optional research dependencies from `research/requirements.txt`.

## Invariants
- Do not import this experimental code from production.

## Test
- `PYTHONPATH=. uv run --frozen python -m pytest -q research/tests/test_theory.py`

## Last verified
- 2026-12-22; owner and exports checked against code.
