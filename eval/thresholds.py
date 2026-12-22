"""Held-out threshold selection. Thresholds are fitted on the calibration split only; the test split is never read."""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from .metrics import Outcome

SET_SPLITS = {"cbse-30-2-1-W1": "calibration", "cbse-30-2-1-W2": "test", "cbse-30-2-1-W3": "test"}
TEAM_SET = "team"
TEAM_CALIBRATION_SHARE = (2, 5)   # 40%


def team_split(writers: Iterable[str]) -> dict[str, str]:
    """Split team writers: order by sha256('team:'+writer); the first ceil(0.4 n) are calibration, the rest test."""
    roster = sorted(set(writers), key=lambda w: hashlib.sha256(f"team:{w}".encode()).hexdigest())
    if any(not w for w in roster):
        raise ValueError("writer ids must be non-empty")
    cut = -(-len(roster) * TEAM_CALIBRATION_SHARE[0] // TEAM_CALIBRATION_SHARE[1])
    return {w: "calibration" if i < cut else "test" for i, w in enumerate(roster)}


def split_for(set_id: str, writer: str | None = None, team_writers: Iterable[str] | None = None) -> str:
    """Split of a ground-truth item. Unknown sets or writers raise (fail closed). The team set needs its roster."""
    if set_id in SET_SPLITS:
        return SET_SPLITS[set_id]
    if set_id == TEAM_SET:
        if writer is None or team_writers is None:
            raise ValueError("the team set needs a writer and the writer roster")
        try:
            return team_split(team_writers)[writer]
        except KeyError:
            raise ValueError(f"unknown team writer {writer!r}") from None
    raise ValueError(f"unknown ground-truth set {set_id!r}")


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
