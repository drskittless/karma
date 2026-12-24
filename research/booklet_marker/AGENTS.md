# research/booklet_marker: Local whole-booklet marking site (trial, issue #63).

Owner: Lane A (rajatgupta8845).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `scheme.py`, `pipeline.py`, `site.py`, `page.html`

## Public API
- None; run `python -m research.booklet_marker.site [--port 8766] [--threads 6]` and open http://127.0.0.1:8766.
  Needs `KARMA_TRAINED_DIR` (a karma-data clone, see `karma_ml/trained`) and the handwriting models under `<KARMA_DATA_DIR>/models`.

## Depends on
- `karma.automark` (ChoiceMarker, MathsMarker), `karma.contracts`, `karma.paths`, `karma_ml.trained` (region detector, ink mask), `karma_ml.hwr` (PP-OCRv5, TexTeller). Never imported by production; never imports `karma_web`.

## Invariants
- Separate from per-question marking in `karma_web`: whole booklets, local only (127.0.0.1, Host checked).
- Uploads, page images and results live under `<KARMA_DATA_DIR>/booklet_marker`, never in the repository.
- Scheme: only scheme facts are read (`question`, `criterion_id`, `expected`, `match`, `maximum`, or the plain form's `answer`/`steps`/`accepted`); a student's `observed`, `proposed` or examiner marks are never read.
- A mark is only the markers' `auto` result: one clear, correct option, or every maths step checked above the threshold.
- Never a machine 0. A clearly read wrong option (reason "option (X) read, the scheme says (Y)" at or above `CHOICE_THRESHOLD`) is "likely wrong, 0 suggested" and counts only when the teacher confirms it. Everything else is "sent for verification", with any partial maths total as advice only.
- A region is tied to a question only by the number written at its start, or as the continuation of the maths answer before it. An unnumbered multiple-choice region is never guessed: it is listed as unmatched. A question with no region goes to the teacher, never 0.
- Only the region detector is used: each answer region is read whole, so the weaker evidence detector is not needed.
- One booklet is marked at a time; models are freed when a job ends.

## Test
- `uv run --frozen python -m pytest -q research/tests/test_booklet_marker.py` (fakes only).

## Last verified
- 2026-12-24; unit tests, and a run on the MAT-04 validation booklet.
