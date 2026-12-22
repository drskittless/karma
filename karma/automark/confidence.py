"""Pure confidence rules. Provisional: A-5's eval/thresholds.json replaces these constants after calibration."""
from __future__ import annotations

import math
from typing import Iterable

DEFAULT_THRESHOLD = 0.99
# Same gates as karma_web/config.py (maths_min_conf 0.99, maths_min_token 0.90): mean >= 0.99 and min >= 0.90
# is equivalent to line_confidence >= 0.99, because a token at 0.90 costs exactly 1 - 0.1 * (1 - 0.90) = 0.99.
MIN_TOKEN_WEIGHT = 0.1          # (1 - 0.99) / (1 - 0.90)


def clamp01(x: float) -> float:
    return 0.0 if not math.isfinite(x) else min(1.0, max(0.0, x))


def line_confidence(mean: float, min_conf: float | None) -> float:
    """Confidence of one read line: the mean, capped by how weak its weakest token was."""
    if min_conf is None:
        return clamp01(mean)
    return round(clamp01(min(mean, 1 - MIN_TOKEN_WEIGHT * (1 - clamp01(min_conf)))), 12)


def question_confidence(step_confidences: Iterable[float]) -> float:
    """A question is only as sure as its least sure step; no steps means no confidence."""
    values = [clamp01(c) for c in step_confidences]
    return min(values) if values else 0.0
