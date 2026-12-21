# karma/scoring: Bounded maths verification, LaTeX conversion and hidden proposals.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `latex.py`, `maths.py`, `shadow.py`

## Public API
- `latex`: `to_linear`, `try_linear`.
- `maths`: `verify_step`, `StepVerdict`, `Status`, `parse`, `parse_chain`, `equal`, `Unsupported`, `InvalidMaths`.
- `shadow`: `ShadowLog`, `Proposal`, `Hidden`.

## Depends on
- sympy; `latex.py` uses `maths.py`. Never import web, ML or research packages.

## Invariants
- Never eval student text. Unsupported or ambiguous input must return REFER; proposals never change official marks.
- Deferred parser findings are in `docs/product/audit/A2_CORE_LOGIC_CORRECTNESS.md`.

## Test
- `uv run --frozen python -m pytest -q tests/test_scoring.py tests/test_latex_linear.py tests/test_maths_limits.py`

## Last verified
- 2026-12-22; owners and public API checked against code.
