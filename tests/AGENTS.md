# tests: Backend tests and shared test fixtures.

Owner: mixed by file; see Owns.
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Integrator (drskittless): `conftest.py`, `contracts/`, and the cross-lane tests `test_maths_stage.py`, `test_texteller_reader.py`, `test_paths.py`, and `test_same_answer.py` (made-up answers, no models)
- Lane A (rajatgupta8845): `test_latex_linear.py`, `test_maths_limits.py`, `test_recognizers_lines.py`, `test_scoring.py`, `engine/`
- Lane B (parthmehrotra-py): `test_acceptance.py`, `test_auto_mark.py`, `test_autoscore.py`, `test_compare_answers.py`, `test_config_limits.py`, `test_documents.py`, `test_exam_reader.py`, `test_mark_question.py`, `test_markers.py`, `test_marking_queue.py`, `test_page_turns.py`, `test_roles_workflow.py`, `test_route_inventory.py`, `test_scheme_marks.py`, `test_sheet_english.py`, `test_sheet_margin.py`, `test_sheet_steps.py`, `test_sheet_tester.py`, `test_spa.py`, `test_web_api.py`, `golden/` (exclusive), `workflow/`

## Public API
- `conftest.py` fixtures shared by all tests.

## Depends on
- `karma`, `karma_web`, `karma_ml` under test.

## Invariants
- Synthetic data and scratch databases only. Tests must not need private models unless explicitly gated.
- `test_documents.py` covers queue upgrade, interrupted claims, clean restarts, crashes, busy-reader retries, concurrent rescans, write locks and background worker startup with scratch SQLite files. `held_work` is a spawned worker that pauses while the `hold` file exists; always remove the file or close the app.
- `test_auto_mark.py` covers the Lane B exam opt-in, active workspace evidence, measured audit timing and replay with the fake marking service.
- `test_page_turns.py` covers pages turned or rescanned while their maths is being read, with stub readers and made-up lines. Its queue mode is "off", so a turn only queues; the stub reader fails the test if it is called too often.
- `test_marking_queue.py` covers the background queue and the `KARMA_AUTO_MARKER` choice with fakes only; it holds workers with events and closes them.

## Test
- `uv run --frozen python -m pytest -q tests/test_acceptance.py` (narrow); full suite `uv run --frozen python -m pytest -q`.
- Issue #13 regressions live in `test_acceptance.py` (release and export gates, receipt rounding) and `test_web_api.py` (signed scheme replay integrity and JSON/CSV rounding).

## Last verified
- 2026-12-23; owners checked against ownership list.
