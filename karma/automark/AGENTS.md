# karma/automark: Automatic marking engines built on the frozen marking contract.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `protocols.py`, `confidence.py`, `maths.py`

## Public API
- `protocols`: `LineReading`, `AnswerReader`, `ReaderUnavailable`.
- `confidence`: `DEFAULT_THRESHOLD`, `MIN_TOKEN_WEIGHT`, `line_confidence`, `question_confidence`.
- `maths`: `MathsMarker` (a `MarkingService`), `MODEL`, `MODEL_VERSION`.

## Depends on
- `karma.contracts`, `karma.scoring`. Never import `karma_ml`, `karma_web` or `research`; readers are injected through `AnswerReader`.

## Invariants
- Auto only when every step is evidenced, nothing contradicts it and the question confidence reaches the threshold; then marks equal the full step marks.
- Everything else routes to the teacher with `marks=None` and zero awards, never a machine 0: OR groups, non-maths or uncheckable schemes (checked before any reader call), an unavailable or missing reader, unreadable, unsupported or low-confidence lines.
- Units belong in the scheme value (`616 cm^2`): `mm`, `cm`, `km` and `kg` are single symbols, one-letter units are ordinary letters. A missing or wrong unit goes to the teacher. List both `616` and `616 cm^2` to accept either.
- Checking one answer stops after `CHECK_SECONDS` and the whole question goes to the teacher, so a huge answer cannot block the checker.
- Student text and reader output are untrusted and never evaluated; any checker failure becomes REFER.
- A line that shares a variable with the evidencing line but evidences no step's value is a contradiction and refers the step, unless it comes before the solution and the solution satisfies it (`2x = 10`, then `x = 5`).
- After the evidencing line, a line that no step explains and that may state a value refers the step, whether or not it can be checked (`120`, `120 cm`, `Ans = 120`, `2x+1 = 11`). Numbers written as words are not noticed. So does an uncheckable later line read below the threshold.
- `confidence.py` constants are provisional (they match `karma_web/config.py` gates 0.99 and 0.90); A-5's `eval/thresholds.json` replaces them.
- Deterministic: the same request gives the same result (timings aside).

## Test
- `uv run --frozen python -m pytest -q tests/engine tests/contracts`

## Last verified
- 2026-12-22; owners and public API checked against code.
