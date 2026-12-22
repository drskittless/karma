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
- LaTeX: a raised dot between two digits is a decimal point (10·5 is 10.5); a second one is refused.
- Two number tokens side by side ("3 5") are Unsupported (no implicit juxtaposition).
- Size limits: expanded terms estimated before `sp.expand` (`MAX_TERMS`=2000) and before `sp.cancel` (`MAX_CANCEL_TERMS`=200); larger expressions REFER.
- Comparison is three-valued (equal / different / undecided) via private `_compare`; undecided becomes REFER. Differences that cancel to 0 (e.g. (x^2-1)/(x-1)=x+1) are equal. Public `equal()` still returns bool.
- `verify_step` returns REFER "scheme value not checkable" when `check_result`/`check_method` cannot be parsed; it never raises.

## Test
- `uv run --frozen python -m pytest -q tests/test_scoring.py tests/test_latex_linear.py tests/test_maths_limits.py tests/engine`

## Last verified
- 2026-12-22; owners and public API checked against code.
