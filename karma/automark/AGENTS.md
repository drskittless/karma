# karma/automark: Automatic marking engines built on the frozen marking contract.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `protocols.py`, `choice.py`, `confidence.py`, `maths.py`, `service.py`, `prompt.py` (prose prompt, schema, sanitising), `spans.py` (quote verification)

## Public API
- `protocols`: `LineReading`, `AnswerReader`, `ReaderUnavailable`, `LLMClient`.
- `confidence`: `DEFAULT_THRESHOLD`, `MIN_TOKEN_WEIGHT`, `line_confidence`, `question_confidence`.
- `choice`: `ChoiceMarker` (a `MarkingService` for one `mcq` step), `split_line`, `CHOICE_THRESHOLD`. `accepted` is the option letter, then optionally the option's value.
- `service`: `QuestionMarker(maths, choice)`, which picks the marker by step kind.
- `maths`: `MathsMarker` (a `MarkingService`), `MODEL`, `MODEL_VERSION`.
- `prompt`: `PROMPT_VERSION`, the `MAX_*_CHARS` caps, `PromptError`, `PromptTooLong`, `INSTRUCTION_PATTERN`, `sanitise`, `label_map`, `decision_schema`, `build_prompt`, `prompt_fits`, `addressed_to_marker`.
- `spans`: `SpanMatch`, `normalise`, `verify_quote`, `keyword_overlap`.

## Depends on
- `karma.contracts`, `karma.scoring`. Never import `karma_ml`, `karma_web` or `research`; readers are injected through `AnswerReader`.

## Invariants
- Auto only when every step is evidenced, nothing contradicts it and the question confidence reaches the threshold; then marks equal the full step marks.
- Everything else routes to the teacher with `marks=None` and zero awards, never a machine 0: OR groups, non-maths or uncheckable schemes (checked before any reader call), an unavailable or missing reader, unreadable, unsupported or low-confidence lines.
- Student text and reader output are untrusted and never evaluated; any checker failure becomes REFER.
- A line that shares a variable with the evidencing line but evidences no step's value is a contradiction and refers the step.
- A later line that no step explains and whose final value is a number states a different final value and refers the step.
- `confidence.py` constants are provisional (they match `karma_web/config.py` gates 0.99 and 0.90); A-5's `eval/thresholds.json` replaces them.
- Choice: full marks only for one clear, correct letter. All other writing must be a question number before the letter or a value the scheme lists; a missing, unclear, conflicting or wrong letter goes to the teacher.
- `CHOICE_THRESHOLD` (0.60) is provisional and separate from the maths threshold: correct letters read by PP-OCRv5 score about 0.56 to 0.92.
- Prose prompts (A-4a):
  - Schema and prompt never contain marks. The schema enum is the point labels `P1..Pn` (`label_map` maps back to step ids); raw ids never reach the prompt. A-4b must re-check that each label appears exactly once (`uniqueItems` is unreliable in llama.cpp grammars).
  - Question, scheme and answer go through `sanitise` (special tokens, role markers, invisible characters removed; every remaining `<` and `>` made full-width). The answer sits last inside hash-derived tags. `build_prompt` fails closed (`PromptError`) unless the structure is exactly as built, and never truncates (`PromptTooLong`).
  - Question mark annotations such as `(3 marks)` or `[2]` are removed. `addressed_to_marker` runs on sanitised text; spaced-out letters and look-alike letters from other scripts are not detected, so it is a pre-filter, not a defence.
  - A quote counts only when `verify_quote` finds it in the answer and it is not mostly copied from the question. A-4b auto-awards only on `score == 1.0` (exact after normalisation); fuzzy matches (`max_edit_ratio`) may only lower confidence or route to the teacher, because one-word edits can flip the meaning (mitosis/meiosis).
- Deterministic: the same request gives the same result (timings aside).

## Test
- `uv run --frozen python -m pytest -q tests/engine tests/contracts`

## Last verified
- 2026-12-22; owners and public API checked against code.
