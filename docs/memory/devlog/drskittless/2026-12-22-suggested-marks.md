# 2026-12-22 · Issue #17, suggested marks

## Done
- `MathsMarker(suggest=True)` gives a suggested total when an answer goes to the teacher but every step could be checked. The default is unchanged.
- `POST /api/mark-question` returns it as `suggested_marks`, with `suggested` per step. `marks` stays empty for the teacher.
- There is no suggestion when any step could not be read or checked, and never a suggestion of 0.

## Next
- Show it on the "Try one question" page.

## Gotchas
- A suggestion is not a machine mark and nothing is saved.
