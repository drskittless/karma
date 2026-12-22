"""Ground-truth loaders (GT-1 marks.csv + scheme.json, GT-2 discovery). Data lives in KARMA_DATA_DIR, never in git.

Format: docs/team/PHASE2_SPLIT.md section 3. Calibration mode opens only calibration-split sets; final mode only test sets.
GT-2 `questions.json` and the `regions.json` that maps answers to scan regions are undefined, so those loaders report that.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Mapping

from .thresholds import SET_SPLITS, TEAM_SET, split_for, team_split
from .tolerance import within

COLUMNS = ("set_id", "question_id", "part", "max_marks", "marker", "mark", "step_marks_json", "page", "notes")
# The main marker per paper (PHASE2_SPLIT.md section 3): marks.csv holds real marker names and "primary" means nothing.
# Keys equal the set folder name and the marks.csv set_id, which are the keys of thresholds.SET_SPLITS.
MAIN_MARKERS = {"cbse-30-2-1-W1": "Kshitij", "cbse-30-2-1-W2": "Parth", "cbse-30-2-1-W3": "Kshitij"}
_NUMBER = re.compile(r"\d+(\.\d+)?|\d+/\d+")


class GroundTruthError(ValueError):
    """Invalid ground-truth file; `errors` lists every problem found (row numbers, no student text)."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors[:5]) + (f" (+{len(errors) - 5} more)" if len(errors) > 5 else ""))
        self.errors = errors


class FormatUndefined(NotImplementedError):
    """The file format is not yet defined by the integrator; nothing is guessed."""


@dataclass(frozen=True)
class GtItem:
    set_id: str
    question_id: str
    part: str
    max_marks: Fraction
    marker: str
    mark: Fraction | None              # None: the marker left it blank (counted, never treated as 0)
    step_marks: dict[str, Fraction] | None
    page: str
    notes: str

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.set_id, self.question_id, self.part)


@dataclass(frozen=True)
class GtSet:
    set_id: str
    path: Path
    writers: tuple[str, ...] | None = None    # team set only: the writers belonging to the requested mode


def _fraction(text: str) -> Fraction:
    text = text.strip()
    if not _NUMBER.fullmatch(text):
        raise ValueError(f"not a mark: {text!r}")
    return Fraction(text)


def _step_marks(text: str) -> dict[str, Fraction] | None:
    if not text.strip():
        return None
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("step_marks_json must be an object")
    return {str(k): _fraction(str(v)) for k, v in data.items()}


def load_marks_csv(path: str | Path) -> list[GtItem]:
    """Parse marks.csv strictly. Raises GroundTruthError listing every bad row."""
    errors: list[str] = []
    items: list[GtItem] = []
    seen: set[tuple] = set()
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise GroundTruthError([f"missing columns: {', '.join(missing)}"])
        for row_no, row in enumerate(reader, start=2):
            try:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("wrong number of fields")
                for name in ("set_id", "question_id", "marker"):
                    if not row[name].strip():
                        raise ValueError(f"{name} is empty")
                max_marks = _fraction(row["max_marks"])
                mark = _fraction(row["mark"]) if row["mark"].strip() else None
                if max_marks <= 0:
                    raise ValueError("max_marks must be positive")
                if mark is not None and mark > max_marks:
                    raise ValueError("mark exceeds max_marks")
                item = GtItem(row["set_id"].strip(), row["question_id"].strip(), row["part"].strip(), max_marks,
                              row["marker"].strip(), mark, _step_marks(row["step_marks_json"]),
                              row["page"].strip(), row["notes"])
                if item.key + (item.marker,) in seen:
                    raise ValueError("duplicate (set, question, part, marker)")
                seen.add(item.key + (item.marker,))
                items.append(item)
            except (ValueError, ZeroDivisionError) as exc:      # json.JSONDecodeError is a ValueError
                errors.append(f"row {row_no}: {exc}")
    if errors:
        raise GroundTruthError(errors)
    return items


def blank_count(items: list[GtItem]) -> int:
    return sum(i.mark is None for i in items)


def _set_name(set_id: str) -> str:
    """Team rows are written `team:<writer>`; they all belong to the one team set."""
    return TEAM_SET if set_id == TEAM_SET or set_id.startswith(TEAM_SET + ":") else set_id


def select_main_marks(items: list[GtItem], main_markers: Mapping[str, str] | None = None) -> tuple[list[GtItem], list[str]]:
    """The main marker's row per (set, question, part), plus notes on what was skipped.

    The main marker per set comes from MAIN_MARKERS, overridden or extended by `main_markers` (e.g. {"team": "..."}).
    The match is exact and case-sensitive on the stripped name; sorted order is never used. An item is skipped (never
    replaced by another marker's mark) when the main marker's mark is empty or the main marker has no row for it. A set
    with no main marker named yields nothing and a note. A set with a main marker but no rows by it at all raises
    GroundTruthError listing the markers present (a likely typo or wrong case).
    """
    named = {**MAIN_MARKERS, **(main_markers or {})}
    by_set: dict[str, list[GtItem]] = {}
    for item in items:
        by_set.setdefault(_set_name(item.set_id), []).append(item)
    chosen: list[GtItem] = []
    notes: list[str] = []
    for name in sorted(by_set):
        rows = by_set[name]
        keys = {i.key for i in rows}
        marker = (named.get(name) or "").strip()
        if not marker:
            notes.append(f"no main marker named for set {name}: {len(keys)} items skipped")
            continue
        if not any(i.marker == marker for i in rows):
            raise GroundTruthError([f"set {name}: no rows by main marker {marker!r} (markers present: "
                                    f"{', '.join(sorted({i.marker for i in rows}))})"])
        mains = {i.key: i for i in rows if i.marker == marker}
        empty = sum(m.mark is None for m in mains.values())
        absent = len(keys) - len(mains)
        chosen += [m for m in mains.values() if m.mark is not None]
        if empty:
            notes.append(f"set {name}: {empty} items skipped, main marker {marker}'s mark empty")
        if absent:
            notes.append(f"set {name}: {absent} items skipped, no row by main marker {marker}")
    return sorted(chosen, key=lambda i: i.key), notes


def primary_marks(items: list[GtItem], main_markers: Mapping[str, str] | None = None) -> list[GtItem]:
    """The main marker's non-empty mark per (set, question, part); see `select_main_marks` for the rule and the notes."""
    return select_main_marks(items, main_markers)[0]


def human_agreement(items: list[GtItem], main_markers: Mapping[str, str] | None = None) -> tuple[int, int] | None:
    """(pairs agreeing within K5, double-marked pairs): the main marker against the second marker; None if no pairs.

    Only items where both marks are non-empty count. With several other markers the first in sorted name order is used.
    """
    agree = n = 0
    for ref in primary_marks(items, main_markers):
        others = sorted((i for i in items if i.key == ref.key and i.mark is not None and i.marker != ref.marker),
                        key=lambda i: i.marker)
        if others:
            n += 1
            agree += within(others[0].mark, ref.mark, ref.max_marks)
    return (agree, n) if n else None


def load_scheme(path: str | Path):
    """Parse scheme.json with the app's own reader (`karma_web.schemes_io.to_core`; it imports only karma.marking)."""
    from karma_web.schemes_io import to_core
    return to_core(json.loads(Path(path).read_text(encoding="utf-8")), "groundtruth")


def load_team_questions(path: str | Path):
    raise FormatUndefined("GT-2 team/questions.json format is undefined")


def load_regions(path: str | Path):
    raise FormatUndefined("regions.json format is undefined")


def _team_writers(root: Path) -> list[str]:
    """Writer ids from file names under team/answers/<qid>/<writer>.png. Lists names only; opens no file."""
    answers = root / "answers"
    return sorted({f.stem for q in answers.iterdir() if q.is_dir() for f in q.iterdir() if f.suffix == ".png"}) \
        if answers.is_dir() else []


def discover(gt_root: str | Path, mode: str) -> tuple[list[GtSet], list[str]]:
    """Sets available for `mode` ("calibration" or "final") plus notes. Never lists a set of the other split."""
    if mode not in ("calibration", "final"):
        raise ValueError("mode must be 'calibration' or 'final'")
    want = "calibration" if mode == "calibration" else "test"
    root = Path(gt_root)
    if not root.is_dir():
        return [], [f"ground truth folder not found: {root.name}"]
    sets: list[GtSet] = []
    notes: list[str] = []
    for child in sorted(p for p in root.iterdir() if p.is_dir()):
        if child.name == TEAM_SET:
            writers = _team_writers(child)
            split = team_split(writers)
            mine = tuple(w for w in writers if split[w] == want)
            if mine:
                sets.append(GtSet(TEAM_SET, child, mine))
            else:
                notes.append(f"team set has no {want} writers")
        elif child.name in SET_SPLITS:
            if split_for(child.name) == want:
                sets.append(GtSet(child.name, child))
        else:
            notes.append(f"ignored unknown ground-truth folder {child.name!r}")
    if not sets:
        notes.append(f"no {want} sets found")
    return sets, notes
