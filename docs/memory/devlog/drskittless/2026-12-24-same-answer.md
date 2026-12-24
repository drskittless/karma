# 2026-12-24 · Issue #60, the same answer written differently

## Done
- `scripts/same_answer.py` draws made-up answers in several fonts, blurs, tilts and fades them, and changes the wording and step order. It marks each one with the real models and reports any mark that depends on the look.
- Full run on four questions: 56 of 69 right answers got full marks, 13 went to a teacher and none got the wrong marks. All 48 wrong answers went to a teacher.

## Next
- Run it again whenever the reader, the maths checker or a limit changes.

## Gotchas
- The fonts are not real handwriting, so this does not measure accuracy on students' answers.
- It needs the local models and at least one of the listed fonts. CI runs only the typed part (`tests/test_same_answer.py`).
- 11 of the 13 referred answers were read correctly, but a line was not read surely enough or an earlier line was in doubt.
