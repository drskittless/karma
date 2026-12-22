"""K5 mark tolerance: 10% of the question maximum, rounded UP to the next 0.5. Exact Fraction arithmetic."""
from __future__ import annotations

import math
from fractions import Fraction


def _exact(value, name: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (Fraction, int)):
        raise TypeError(f"{name} must be a Fraction (or int), not {type(value).__name__}")
    return Fraction(value)


def tolerance(max_marks: Fraction) -> Fraction:
    """Largest allowed |ai - human|: ceil(max / 5) halves, i.e. 10% of max rounded up to a multiple of 0.5."""
    maximum = _exact(max_marks, "max_marks")
    if maximum <= 0:
        raise ValueError("max_marks must be positive")
    return Fraction(math.ceil(maximum / 5), 2)


def within(ai: Fraction, human: Fraction, max_marks: Fraction) -> bool:
    """True when the AI mark is within the K5 tolerance of the human mark (inclusive)."""
    return abs(_exact(ai, "ai") - _exact(human, "human")) <= tolerance(max_marks)
