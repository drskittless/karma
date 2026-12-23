"""Held-out threshold selection. Thresholds are fitted on the calibration split only; the test split is never read."""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from .metrics import Outcome

CALIBRATION_SHARE = 0.4


def script_split(package: str, script: str) -> str:
    """"calibration" or "test" for one answer script (K26): a fixed hash of `<package>/<script>`, so a script never
    changes sides whatever else is added later. All answers of a script are on the same side."""
    share = int(hashlib.sha256(f"{package}/{script}".encode()).hexdigest()[:8], 16) / 2**32
    return "calibration" if share < CALIBRATION_SHARE else "test"


def _calibration_only(outcomes: list[Outcome]) -> None:
    if any(o.split != "calibration" for o in outcomes):
        raise ValueError("threshold selection accepts calibration outcomes only")


def select_threshold(outcomes: list[Outcome], target: float = 0.95, min_auto: int = 20) -> float | None:
    """Lowest confidence t whose auto items (eligible, confidence >= t) reach `target` accuracy with >= min_auto items.

    Returns None when no t qualifies, which means never auto-mark.
    """
    _calibration_only(outcomes)
    if not 0.0 < target <= 1.0 or min_auto < 1:
        raise ValueError("target must be in (0, 1] and min_auto at least 1")
    eligible = sorted((o for o in outcomes if o.eligible), key=lambda o: -o.confidence)
    best, n, correct = None, 0, 0
    for i, o in enumerate(eligible):
        n, correct = n + 1, correct + o.is_correct()
        if i + 1 < len(eligible) and eligible[i + 1].confidence == o.confidence:
            continue                      # finish the tie group: auto at t takes every item with confidence >= t
        if n >= min_auto and correct / n >= target:
            best = o.confidence           # descending pass, so the last qualifying t is the lowest
    return best


def select_thresholds(outcomes: list[Outcome], target: float = 0.95, min_auto: int = 20) -> dict:
    """{subject: {"threshold": t|None, "kinds": {kind: t|None}}}. A kind cell with fewer than min_auto calibration
    items inherits its subject's threshold; a kind with enough items that cannot reach the target gets None."""
    _calibration_only(outcomes)
    by_subject: dict[str, list[Outcome]] = defaultdict(list)
    for o in outcomes:
        by_subject[o.subject].append(o)
    result = {}
    for subject, items in sorted(by_subject.items()):
        subject_t = select_threshold(items, target, min_auto)
        kinds: dict[str, list[Outcome]] = defaultdict(list)
        for o in items:
            kinds[o.kind].append(o)
        result[subject] = {"threshold": subject_t, "kinds": {
            kind: select_threshold(cell, target, min_auto) if len(cell) >= min_auto else subject_t
            for kind, cell in sorted(kinds.items())}}
    return result


def load_thresholds(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("version") != 1 or data.get("status") not in {"uncalibrated", "calibrated"}:
        raise ValueError("unsupported thresholds file")
    return data


def write_thresholds(path: str | Path, data: dict) -> None:
    """Deterministic JSON: sorted keys, two-space indent, LF line ends, trailing newline."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, sort_keys=True, indent=2) + "\n")
