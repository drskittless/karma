# 2026-12-24 · Issue #60, clearer accuracy numbers

## Done
- The accuracy report counts how many automatic marks are more than, the same as and fewer than the teacher's, and gives the average difference. The K5 tolerance hid small differences.
- In calibration mode it also has a table for the limits 90%, 92%, 95%, 97% and 99%.

## Next
- Run it on real handwritten answers, wrong ones included, and choose the limit in #60 from the "More than the teacher" column.

## Gotchas
- Every answer is marked again at each limit, because the marker also uses its limit to doubt other lines. The photos are read only once.
- The marker's confidence joins the average and the weakest token in one number. The draft scores in the app use two settings (`KARMA_MATHS_MIN_CONF`, `KARMA_MATHS_MIN_TOKEN`), so the two match only at 99%.
