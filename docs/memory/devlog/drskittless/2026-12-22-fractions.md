# 2026-12-22 · Issue #11, reading real maths handwriting

## Done
- The maths reader keeps the bottom of a fraction on the line of its top when a pen-drawn fraction bar lies between them (`_join_fractions` in `karma_ml/hwr/recognizers.py`).
- A raised dot between two digits is a decimal point: `10·5` is 10.5.
- Read four real answers before and after. Fractions such as 22/7, 23/120 and 125/4, and decimals such as 306.25, now come out as checkable maths. They did not before.

## Next
- Units after the final number, and lines that are only words.

## Gotchas
- A leading `=>` is still sometimes read as a digit (`=> 125` as `9125`). Cutting the arrow off the image was tried and dropped: it also cut off a real `4` in some handwriting-style fonts.
- Cancel strokes and crossings-out still add stray digits. Those answers go to a teacher.
- The booklet pipeline groups lines from stored boxes in `karma_web/processing.py`, so it gets the decimal point but not the fraction joining.
