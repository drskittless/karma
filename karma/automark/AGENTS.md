# karma/automark: Automatic marking engines built on the frozen marking contract.

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `protocols.py`, `choice.py`, `confidence.py`, `labels.py` (word labels before `=`), `maths.py`, `service.py`, `prompt.py` (prose prompt, schema, sanitising), `spans.py` (quote verification), `prose.py` (theory and English markers)

## Public API
- `protocols`: `LineReading`, `AnswerReader`, `ReaderUnavailable`, `LLMClient`.
- `confidence`: `DEFAULT_THRESHOLD`, `MIN_TOKEN_WEIGHT`, `line_confidence`, `question_confidence`.
- `choice`: `ChoiceMarker` (a `MarkingService` for one `mcq` step), `split_line`, `CHOICE_THRESHOLD`. `accepted` is the option letter, then optionally the option's value.
- `service`: `QuestionMarker(maths, choice)`, which picks the marker by step kind.
- `labels`: `step_labels`, `read_label`, `letter_steps`, `Label`, `MAX_LABEL`.
- `maths`: `MathsMarker` (a `MarkingService`; `suggest=True` returns a teacher-routed total when every step was checked), `MODEL`, `MODEL_VERSION`.
- `prompt`: `PROMPT_VERSION`, the `MAX_*_CHARS` caps, `PromptError`, `PromptTooLong`, `INSTRUCTION_PATTERN`, `sanitise`, `label_map`, `decision_schema`, `build_prompt`, `prompt_fits`, `addressed_to_marker`, `has_control_tokens`.
- `spans`: `SpanMatch`, `normalise`, `verify_quote`, `keyword_overlap`, `scheme_word_share`.
- `prose`: `ProseMarker`, `TheoryMarker`, `EnglishMarker` (`MarkingService`s with an injected reader and `LLMClient`), `MODEL`, `MODEL_VERSION`.

## Depends on
- `karma.contracts`, `karma.scoring`. Never import `karma_ml`, `karma_web` or `research`; readers are injected through `AnswerReader`.

## Invariants
- Auto only when every step is evidenced, nothing contradicts it and the question confidence reaches the threshold; then marks equal the full step marks.
- With `suggest=True` only, a teacher-routed result may carry a total above 0 as advice, when no step was referred and any missing step could not be hiding in an unread line. Callers must never record it as a mark.
- Otherwise everything else routes to the teacher with `marks=None` and zero awards, never a machine 0: OR groups, non-maths or uncheckable schemes (checked before any reader call), an unavailable or missing reader, unreadable, unsupported or low-confidence lines.
- Units are read only when a scheme value ends in one (`616 cm^2`, `17.5 m`; also `s`, `g`, `h`, `kg`, `m/s`, `km/h`). The unit is split off and compared by name, never multiplied. A missing, wrong or second unit goes to the teacher, and so does a scheme value with several units (`5 m 30 cm`). Leave a space before a one-letter unit: `17.5m` is read as algebra. List both `616` and `616 cm^2` to accept either. Never list a dimensions answer (`12 cm × 5 cm`) as one value. Other units (litres, inches, degrees) on a line before the answer are not noticed.
- A word before `=` is a label only when the step's scheme description is a plain name (`Area`, `Area of the rectangle`) and the word is that name or its standard short form in capitals (`SI`, `HCF`). Nothing is guessed: `Profit %` accepts no label, and neither does `Answer`, except the word `Answer` itself. A label counts only for its own step. Any other word stays unreadable. An earlier line that mentions the step's name with another value, or that cannot be checked, refers the step. A word formula that states no value (`Area = l × b`, `Volume = πr²h`) is skipped. A line under a label belongs to that label. Once a label is used, its letter belongs to the same step on every line: after `Interest = 1200`, `I = 6200` is a second value for the interest, not the amount. A letter two labelled steps share earns neither.
- Checking one answer stops after `CHECK_SECONDS` and the whole question goes to the teacher, so a huge answer cannot block the checker.
- Student text and reader output are untrusted and never evaluated; any checker failure becomes REFER.
- A line that shares a variable with the evidencing line but evidences no step's value is a contradiction and refers the step, unless it comes before the solution, the solution satisfies it and every real solution it has is an accepted value (`2x = 10`, then `x = 5`; not `(x-5)(x-7) = 0`, then `x = 5`).
- After the evidencing line, a line that no step explains and that may state a value refers the step, whether or not it can be checked (`120`, `120 cm`, `Ans = 120`, `2x+1 = 11`). Numbers written as words are not noticed. So does an uncheckable later line read below the threshold.
- `confidence.py` constants are provisional (they match `karma_web/config.py` gates 0.99 and 0.90); A-5's `eval/thresholds.json` replaces them.
- Choice: full marks only for one clear, correct letter. All other writing must be a question number before the letter or a value the scheme lists; a missing, unclear, conflicting or wrong letter goes to the teacher.
- `CHOICE_THRESHOLD` (0.60) is provisional and separate from the maths threshold: correct letters read by PP-OCRv5 score about 0.56 to 0.92.
- Prose prompts (A-4a):
  - Schema and prompt never contain marks. The schema enum is the point labels `P1..Pn` (`label_map` maps back to step ids); raw ids never reach the prompt. A-4b must re-check that each label appears exactly once (`uniqueItems` is unreliable in llama.cpp grammars).
  - Question, scheme and answer go through `sanitise` (special tokens, role markers, invisible characters removed; every remaining `<` and `>` made full-width). The answer sits last inside hash-derived tags. `build_prompt` fails closed (`PromptError`) unless the structure is exactly as built, and never truncates (`PromptTooLong`).
  - Question mark annotations such as `(3 marks)` or `[2]` are removed. `addressed_to_marker` runs on sanitised text; spaced-out letters and look-alike letters from other scripts are not detected, so it is a pre-filter, not a defence.
  - A quote counts only when `verify_quote` finds it in the answer and it is not mostly copied from the question. A-4b auto-awards only on `score == 1.0` (exact after normalisation); fuzzy matches (`max_edit_ratio`) may only lower confidence or route to the teacher, because one-word edits can flip the meaning (mitosis/meiosis).
- Prose routing (A-4b), the model can only lower automation and marks come only from the scheme:
  - Teacher before any model call: OR group, wrong subject, bad scheme (steps not `point`, marks not positive `Fraction`s, over `max_steps`, English steps or phrases that mention expression, grammar, style, tone, coherence, structure, layout, word limit and similar), no or unreadable answer (non-str text, reader confidence outside [0,1], over 20% empty lines, median line confidence under 0.5), over-long or under 3 words, chat tokens or control characters in the answer (`has_control_tokens`), `addressed_to_marker` (includes labels such as `P1 =`, `verdict:` and "dear evaluator"), keyword stuffing (80% scheme words and under 5 others), no LLM, prompt refused or too big.
  - Teacher after the call: exception, reply not exactly one valid decision per label (re-checked here, and any error while routing), `unclear`, `not_met` with a quote, a `met` quote that is not exact on whole words (`score < 1.0`), copied from the question, covering under half the step's keywords, in a sentence with a negation or contrast word the step does not use, or sharing words with another met step's quote; no point met (never a machine 0); or a `not_met` with `allow_partial` off (the default).
  - A met step's confidence is the weakest covered line times `0.5 + 0.5 * keyword overlap`; a `not_met` step's is the answer confidence times `1 - overlap` over the whole answer. A met step whose `requires` is not met, without `carry_forward`, awards 0, repeated until stable.
  - `allow_partial` is off by default until thresholds are calibrated (A-5): a missed point made in other words has overlap 0, so a `not_met` verdict would carry confidence 1.0 and be deducted with no threshold able to catch it. With it off, any missed point sends the whole answer to the teacher (`marks=None`, zero awards); `allow_partial=True` is opt-in only.
  - Auto marks are the sum of met steps' marks. The threshold is the last comparison and nothing else depends on it.
  - Teacher results keep evidence and confidence with `marks=None` and zero awards. Student text and model output are never logged above DEBUG.
- Deterministic: the same request gives the same result (timings aside).

## Test
- `uv run --frozen python -m pytest -q tests/engine tests/contracts`

## Last verified
- 2026-12-22; owners and public API checked against code.
