# 2026-12-23 · Issue #11, word labels before the equals sign

## Done
- `Area = 100 cm^2`, `SI = 1200` and `Amount = 6200` are marked when the word is the name of the step in the scheme. Before, any word sent the whole answer to a teacher.
- A label counts only for its own step. `Perimeter = 100` for an area goes to a teacher.

## Next
- `Area = l × b = 12.5 × 8 = 100` on one line still goes to a teacher, as `A = l × b = ...` does.

## Gotchas
- The scheme writer controls this: the step description must be the plain name (`Area`). `Profit %`, `Answer` and `Substitutes and simplifies` accept no quantity label.
- The first version guessed names from longer descriptions and from the question. Review found it marked `Profit = 20` for a step called `Profit %`, so all guessing was removed.
- TexTeller joins words (`Areaofrectangle`, `Simpleinterest`), so labels are compared without spaces.
- The label becomes its first letter, so `Area = 90` and `A = 100` are seen as two values for one thing.
- Known limit: `Area = l*b`, then `l = 10, b = 9`, then `= 90`, then `Area = 100` is marked, because `= 90` is no longer directly under the label.
- Known limit, on `main` too: TexTeller ignores a line drawn through the writing, so a crossed-out `100` can be marked. This needs an image check in the reader.
- Review of PR 49 found that `Interest = 1200`, then `I = 6200` earned the amount too. A letter now belongs to the step whose label was used.
