# 2026-12-22 · Issue #11, maths marker

## Done
- After a proven step, a later line that holds a number and that no step explains sends the answer to a teacher, even when it cannot be checked (`120 cm`, `Ans = 120`). Before, those wrong final answers got full marks.
- An equation written before the solution is no longer a contradiction when the solution satisfies it, so `2x = 10` then `x = 5` is marked. An equation after the solution still goes to a teacher, because it may be the final answer.
- That equation must have no other real solution than the accepted values. Otherwise wrong working or a lost root (`(x-5)(x-7) = 0`, then `x = 5`) got full marks. Equations above degree 2 go to a teacher.
- Checking an answer now stops after 5 seconds and the question goes to a teacher. A small request with costly formulas could otherwise keep the checker busy for hours.

## Next
- Units: a correct answer that ends in a unit (`118 cm`) goes to a teacher until the scheme's unit can be compared.

## Gotchas
- A wrong value before correct working still gets full marks. This was accepted in the #25 review.
- Numbers written as words (`one hundred and twenty`) after the answer are not noticed.
- A formula before the answer that uses the same letter (`h = 25t - 5t^2`, then `h = 31.25`) still goes to a teacher.
