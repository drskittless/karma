# 2026-12-24: Answer Sheet Tester, English schemes and Maths marking points

## Done
- `scheme_english.py` reads nested English schemes (question, choice, part) on every page and reports questions, parts, pages, marks and gaps. An incomplete English scheme stops marking.
- `sheet_labels.py` follows the labels the student wrote. Headings get their own box kind. A number that was not readable is taken from the order, shown with "?" and gets no marks until a person confirms it.
- `sheet_english.py` suggests marks only for a matching option letter or a word-for-word short fact.
- `sheet_steps.py` looks for each Maths marking point in the working. Seen points add up to "at least" that many marks; the others go to the teacher.
- `sheet_margin.py` reads the numbers left of the red margin line on their own and cuts the Maths answer boxes at them.

## Gotchas
- "Ans 30." is often read as "An830.": the "s" becomes a digit. Booklets without a red line keep the older numbering.
- In a row such as "Ans 1", "1.", "Ans (i)" the bare "1." must not lower the certainty of the number above it, but a lone "1" after question 10 may be a misread "11".
- Geometry equalities ("AP = AS") and points with a longer reason always stay with the teacher, even when their equations are found.
- The checks used official booklets on this computer only: a trial run, never results.

## Next
- Correct/Wrong buttons, summary and download; `docs/API.md` and `docs/DEVELOPMENT.md` before the PR.
