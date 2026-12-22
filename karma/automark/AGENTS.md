# karma/automark: Automatic marking engines built on the frozen marking contract.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `protocols.py`, `choice.py`, `confidence.py`, `maths.py`

## Public API
- `protocols`: `LineReading`, `AnswerReader`, `ReaderUnavailable`.
- `confidence`: `DEFAULT_THRESHOLD`, `MIN_TOKEN_WEIGHT`, `line_confidence`, `question_confidence`.
- `choice`: `ChoiceMarker` (a `MarkingService` for one `mcq` step), `split_line`, `CHOICE_THRESHOLD`. `accepted` is the option letter, then optionally the option's value.
- `maths`: `MathsMarker` (a `MarkingService`), `MODEL`, `MODEL_VERSION`.

## Depends on
- `karma.contracts`, `karma.scoring`. Never import `karma_ml`, `karma_web` or `research`; readers are injected through `AnswerReader`.

## Invariants
- Auto only when every step is evidenced, nothing contradicts it and the question confidence reaches the threshold; then marks equal the full step marks.
- Everything else routes to the teacher with `marks=None` and zero awards, never a machine 0: OR groups, non-maths or uncheckable schemes (checked before any reader call), an unavailable or missing reader, unreadable, unsupported or low-confidence lines.
- Student text and reader output are untrusted and never evaluated; any checker failure becomes REFER.
- A line that shares a variable with the evidencing line but evidences no step's value is a contradiction and refers the step.
- A later line that no step explains and whose final value is a number states a different final value and refers the step.
- `confidence.py` constants are provisional (they match `karma_web/config.py` gates 0.99 and 0.90); A-5's `eval/thresholds.json` replaces them.
- Choice: full marks only for one clear, correct letter. Everything else on the paper must be a question number or a value the scheme lists; a missing, unclear, conflicting or wrong letter goes to the teacher.
- `CHOICE_THRESHOLD` (0.60) is provisional and separate from the maths threshold: correct letters read by PP-OCRv5 score about 0.56 to 0.92.
- Deterministic: the same request gives the same result (timings aside).

## Test
- `uv run --frozen python -m pytest -q tests/engine tests/contracts`

## Last verified
- 2026-12-22; owners and public API checked against code.
