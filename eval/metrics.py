"""Pure evaluation metrics: Wilson bound, character error rate, per-item outcomes and threshold summaries."""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from karma.contracts.marking import MarkResult

from .tolerance import _exact, within

SPLITS = ("calibration", "test")


def wilson_lower(successes: int, n: int, z: float = 1.96) -> float:
    """Lower end of the Wilson score interval for a proportion; 0.0 when there are no trials."""
    if n == 0:
        return 0.0
    if not 0 <= successes <= n:
        raise ValueError("successes must be between 0 and n")
    p, z2 = successes / n, z * z
    centre = p + z2 / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return max(0.0, (centre - margin) / (1 + z2 / n))


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate: Levenshtein distance over the reference length (may exceed 1.0)."""
    if not reference:
        return 0.0 if not hypothesis else 1.0
    previous = list(range(len(hypothesis) + 1))
    for i, r in enumerate(reference, 1):
        row = [i]
        for j, h in enumerate(hypothesis, 1):
            row.append(min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (r != h)))
        previous = row
    return previous[-1] / len(reference)


UNCLEAR = "[?]"


def cer_distance(reference: str, hypothesis: str) -> tuple[int, int]:
    """(edit distance, reference length) where each `[?]` (illegible text) in the reference matches any run of
    characters, including none, at no cost and does not count towards the length."""
    parts = reference.split(UNCLEAR)
    tokens: list[str | None] = []                 # None is a wildcard
    for n, part in enumerate(parts):
        tokens += list(part)
        if n < len(parts) - 1:
            tokens.append(None)
    previous = list(range(len(hypothesis) + 1))
    for t in tokens:
        if t is None:
            best, row = previous[0], []
            for value in previous:                # a wildcard row is the running minimum of the row above
                best = min(best, value)
                row.append(best)
        else:
            row = [previous[0] + 1]
            for j, h in enumerate(hypothesis, 1):
                row.append(min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (t != h)))
        previous = row
    return previous[-1], sum(t is not None for t in tokens)


@dataclass(frozen=True)
class Outcome:
    """One evaluated item. `eligible` means the engine would set a mark at threshold 0 (route auto)."""
    item_id: str
    subject: str
    kind: str
    split: str
    eligible: bool
    confidence: float
    ai_marks: Fraction | None
    human_marks: Fraction
    max_marks: Fraction

    def __post_init__(self) -> None:
        if self.split not in SPLITS:
            raise ValueError(f"split must be one of {SPLITS}")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be a probability")
        _exact(self.human_marks, "human_marks")
        _exact(self.max_marks, "max_marks")
        if self.ai_marks is not None:
            _exact(self.ai_marks, "ai_marks")
        if self.eligible and self.ai_marks is None:
            raise ValueError("an eligible outcome needs ai_marks")

    def is_auto(self, threshold: float | None) -> bool:
        """Auto at t: eligible and confidence >= t. A threshold of None never marks automatically."""
        return threshold is not None and self.eligible and self.confidence >= threshold

    def is_correct(self) -> bool:
        return self.ai_marks is not None and within(self.ai_marks, self.human_marks, self.max_marks)


def outcome_from_result(item_id: str, subject: str, kind: str, split: str, result: MarkResult,
                        human: Fraction, max_marks: Fraction) -> Outcome:
    """Build an Outcome from a MarkResult produced at threshold 0 (so eligibility is independent of any threshold)."""
    eligible = result.route == "auto" and result.marks is not None
    return Outcome(item_id, subject, kind, split, eligible, result.confidence,
                   result.marks if eligible else None, human, max_marks)


def summarise(outcomes: list[Outcome], threshold: float | None) -> dict:
    """Coverage, mark coverage and accuracy (within K5, on auto items) at one threshold."""
    return summarise_auto(outcomes, [o for o in outcomes if o.is_auto(threshold)])


def summarise_auto(outcomes: list[Outcome], auto: list[Outcome]) -> dict:
    """The summary when the automatically marked items are already chosen. `same`, `more` and `less` compare the exact
    marks with the teacher's, so they also show the differences that the K5 tolerance accepts."""
    correct = sum(o.is_correct() for o in auto)
    gaps = [o.ai_marks - o.human_marks for o in auto]
    total_max = sum((o.max_marks for o in outcomes), Fraction(0))
    auto_max = sum((o.max_marks for o in auto), Fraction(0))
    n, n_auto = len(outcomes), len(auto)
    return {
        "n": n, "n_auto": n_auto,
        "coverage": n_auto / n if n else 0.0,
        "mark_coverage": float(auto_max / total_max) if total_max else 0.0,
        "accuracy": correct / n_auto if n_auto else None,
        "wilson_lower": wilson_lower(correct, n_auto),
        "refer_rate": (n - n_auto) / n if n else 0.0,
        "same": sum(g == 0 for g in gaps), "more": sum(g > 0 for g in gaps), "less": sum(g < 0 for g in gaps),
        "mean_difference": float(sum(map(abs, gaps), Fraction(0)) / n_auto) if n_auto else None,
    }
