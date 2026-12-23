"""Ground-truth loaders for the anonymous data packages of K26. Data lives in KARMA_DATA_DIR, never in git.

Format: docs/team/PHASE2_SPLIT.md section 3 (`groundtruth/packages/<package>/`). Everything read here is untrusted:
codes are checked against a strict pattern before they become a path, error messages carry row numbers and never
student text, and calibration mode lists only the file names of the scripts that belong to the calibration split.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .thresholds import script_split
from .tolerance import within

COLUMNS = ("script", "question_id", "part", "max_marks", "mark", "step_marks_json", "page", "notes")
SUBJECTS = ("maths", "theory")                     # Class 10 Maths and Science; there is no English ground truth
CODE = re.compile(r"[A-Za-z0-9_-]+")               # package and script codes
_NUMBER = re.compile(r"\d+(\.\d+)?|\d+/\d+")
_UNSAFE_NAME = re.compile(r"[\x00-\x1f/\\:*?\"<>|]")
Key = tuple[str, str, str, str]                    # (package, script, question_id, part)


class GroundTruthError(ValueError):
    """Invalid ground-truth file; `errors` lists every problem found (row numbers, no student text)."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors[:5]) + (f" (+{len(errors) - 5} more)" if len(errors) > 5 else ""))
        self.errors = errors


def check_code(kind: str, value: str) -> str:
    """A package or script code: letters, digits, `-` and `_` only (so it can never be a path)."""
    if not isinstance(value, str) or not CODE.fullmatch(value):
        raise GroundTruthError([f"{kind} code must use letters, digits, '-' and '_' only"])
    return value


def _safe_name(kind: str, value: str) -> str:
    """A question ID such as `Q36(ii)`: free text, but never able to leave its folder when used as a file name."""
    if not isinstance(value, str) or not value or value in (".", "..") or value != value.strip() or _UNSAFE_NAME.search(value):
        raise GroundTruthError([f"{kind} is empty or has characters that are not allowed in a file name"])
    return value


@dataclass(frozen=True)
class GtItem:
    package: str
    script: str
    question_id: str
    part: str
    max_marks: Fraction
    mark: Fraction | None              # None: no agreed mark (skipped and counted, never treated as 0)
    step_marks: dict[str, Fraction] | None
    page: str
    notes: str

    @property
    def key(self) -> Key:
        return (self.package, self.script, self.question_id, self.part)

    @property
    def is_blank(self) -> bool:
        """The student left it blank: mark 0 and notes starting `blank` (K26). Such answers have no region."""
        return self.mark == 0 and self.notes.strip().lower().startswith("blank")


@dataclass(frozen=True)
class Region:
    page: int                                       # from 1
    box: tuple[float, float, float, float]          # x0, y0, x1, y1 as fractions of the page, from the top left


@dataclass(frozen=True)
class GtPackage:
    code: str
    path: Path
    subject: str
    scripts: tuple[str, ...] = ()                   # script codes of the requested split only (from file names)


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


def load_marks_csv(path: str | Path, package: str, split: str | None = None) -> list[GtItem]:
    """Parse a marks.csv (or marks_second.csv) strictly. Raises GroundTruthError listing every bad row.

    With `split` ("calibration" or "test"), rows of scripts on the other side are skipped unparsed, so a calibration
    run never reads a test mark.
    """
    check_code("package", package)
    errors: list[str] = []
    items: list[GtItem] = []
    seen: set[Key] = set()
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise GroundTruthError([f"missing columns: {', '.join(missing)}"])
        for row_no, row in enumerate(reader, start=2):
            try:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("wrong number of fields")
                script = row["script"].strip()
                if not CODE.fullmatch(script):
                    raise ValueError("script code must use letters, digits, '-' and '_' only")
                if split is not None and script_split(package, script) != split:
                    continue
                question_id = row["question_id"].strip()
                if not question_id:
                    raise ValueError("question_id is empty")
                max_marks = _fraction(row["max_marks"])
                mark = _fraction(row["mark"]) if row["mark"].strip() else None
                if max_marks <= 0:
                    raise ValueError("max_marks must be positive")
                if mark is not None and mark > max_marks:
                    raise ValueError("mark exceeds max_marks")
                item = GtItem(package, script, question_id, row["part"].strip(), max_marks, mark,
                              _step_marks(row["step_marks_json"]), row["page"].strip(), row["notes"])
                if item.key in seen:
                    raise ValueError("duplicate (script, question, part)")
                seen.add(item.key)
                items.append(item)
            except (ValueError, ZeroDivisionError) as exc:      # json.JSONDecodeError is a ValueError
                errors.append(f"row {row_no}: {exc}")
    if errors:
        raise GroundTruthError(errors)
    return items


def counts(items: list[GtItem]) -> dict[str, int]:
    """How many rows have a mark to compare with, are blank answers, or have no agreed mark (skipped)."""
    return {"rows": len(items), "blank": sum(i.is_blank for i in items),
            "marked": sum(i.mark is not None and not i.is_blank for i in items),
            "no_mark": sum(i.mark is None for i in items)}


def human_agreement(marks: list[GtItem], second: list[GtItem]) -> tuple[int, int] | None:
    """(pairs within K5, pairs compared): marks.csv against marks_second.csv by key.

    Only pairs where both marks are non-empty and both rows have the same maximum count. None if there are no pairs.
    """
    other = {i.key: i for i in second}
    agree = n = 0
    for ref in marks:
        peer = other.get(ref.key)
        if ref.mark is None or peer is None or peer.mark is None or peer.max_marks != ref.max_marks:
            continue
        n += 1
        agree += within(peer.mark, ref.mark, ref.max_marks)
    return (agree, n) if n else None


def load_scheme(path: str | Path):
    """Parse scheme.json with the app's own reader (`karma_web.schemes_io.to_core`); it comes back a draft."""
    return load_scheme_doc(path)[0]


def load_scheme_doc(path: str | Path):
    """(draft Scheme, the raw scheme document). The document keeps display text such as each question's `title`."""
    from karma_web.schemes_io import to_core
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    return to_core(doc, "groundtruth"), doc


def load_package(path: str | Path) -> GtPackage:
    """Read package.json. The folder name is the package code; the subject must be maths or theory."""
    root = Path(path)
    check_code("package", root.name)
    try:
        meta = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GroundTruthError([f"package.json unreadable: {type(exc).__name__}"]) from None
    subject = meta.get("subject") if isinstance(meta, dict) else None
    if subject not in SUBJECTS:
        raise GroundTruthError([f"package.json subject must be one of {', '.join(SUBJECTS)}"
                                " (there is no English ground truth)"])
    return GtPackage(root.name, root, subject)


def _region(where: str, entry) -> tuple[Region | None, str]:
    if not isinstance(entry, dict) or set(entry) != {"page", "box"}:
        return None, f"{where}: a region is an object with exactly 'page' and 'box'"
    page, box = entry["page"], entry["box"]
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        return None, f"{where}: page must be an integer from 1"
    if (not isinstance(box, list) or len(box) != 4
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in box)):
        return None, f"{where}: box must be four numbers from 0 to 1"
    x0, y0, x1, y1 = (float(v) for v in box)
    if not (x0 < x1 and y0 < y1):
        return None, f"{where}: box needs x0 < x1 and y0 < y1"
    return Region(page, (x0, y0, x1, y1)), ""


def load_regions(path: str | Path, scripts: set[str] | None = None) -> dict[str, dict[str, list[Region]]]:
    """regions.json -> {script: {question_id: [Region, ...]}} (boxes in reading order). Validated strictly.

    With `scripts`, only those scripts are validated and returned, so calibration never inspects a test script.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError:
        raise GroundTruthError(["regions.json is not valid JSON"]) from None
    if not isinstance(data, dict):
        raise GroundTruthError(["regions.json must be an object keyed by script"])
    errors: list[str] = []
    out: dict[str, dict[str, list[Region]]] = {}
    for script, per_question in data.items():
        if not isinstance(script, str) or not CODE.fullmatch(script):
            errors.append("a script code in regions.json uses characters other than letters, digits, '-' and '_'")
            continue
        if scripts is not None and script not in scripts:
            continue
        if not isinstance(per_question, dict):
            errors.append(f"{script}: must be an object keyed by question_id")
            continue
        for question_id, entries in per_question.items():
            where = f"{script}/{question_id}"
            if not isinstance(question_id, str) or not question_id.strip():
                errors.append(f"{script}: empty question_id")
            elif not isinstance(entries, list) or not entries:
                errors.append(f"{where}: needs a non-empty list of regions (blank answers have no entry)")
            else:
                regions = []
                for n, entry in enumerate(entries):
                    region, why = _region(f"{where}[{n}]", entry)
                    regions.append(region)
                    if why:
                        errors.append(why)
                if all(regions):
                    out.setdefault(script, {})[question_id] = regions
    if errors:
        raise GroundTruthError(errors)
    return out


def load_transcript(package_dir: str | Path, script: str, question_id: str) -> str | None:
    """transcripts/<script>/<question_id>.txt as written (UTF-8), or None if there is none."""
    check_code("script", script)
    _safe_name("question_id", question_id)
    path = Path(package_dir) / "transcripts" / script / f"{question_id}.txt"
    try:
        return path.read_text(encoding="utf-8") if path.is_file() else None
    except (OSError, UnicodeDecodeError) as exc:
        raise GroundTruthError([f"transcript {script}/{question_id} unreadable: {type(exc).__name__}"]) from None


def load_transcripts(package_dir: str | Path, scripts: set[str] | tuple[str, ...]) -> dict[tuple[str, str], str]:
    """{(script, question_id): text} for the given scripts only (pass calibration scripts; transcripts are for CER)."""
    out: dict[tuple[str, str], str] = {}
    for script in sorted(scripts):
        folder = Path(package_dir) / "transcripts" / check_code("script", script)
        if not folder.is_dir():
            continue
        for file in sorted(folder.glob("*.txt")):
            text = load_transcript(package_dir, script, file.stem)
            if text is not None:
                out[(script, file.stem)] = text
    return out


def discover(gt_root: str | Path, mode: str) -> tuple[list[GtPackage], list[str]]:
    """Packages under `<gt_root>/packages` with, per package, only the scripts of the requested split.

    `mode` is "calibration" or "final" (the test split). Script PDFs are listed by file name and never opened here;
    a script of the other split is not even listed.
    """
    if mode not in ("calibration", "final"):
        raise ValueError("mode must be 'calibration' or 'final'")
    want = "calibration" if mode == "calibration" else "test"
    root = Path(gt_root) / "packages"
    if not root.is_dir():
        return [], [f"no packages folder under {Path(gt_root).name}"]
    packages: list[GtPackage] = []
    notes: list[str] = []
    for child in sorted(p for p in root.iterdir() if p.is_dir()):
        try:
            package = load_package(child)
        except GroundTruthError as exc:
            notes.append(f"ignored folder {child.name!r}: {exc.errors[0]}")
            continue
        folder = child / "scripts"
        codes = sorted(f.stem for f in folder.glob("*.pdf") if f.is_file() and CODE.fullmatch(f.stem)) \
            if folder.is_dir() else []
        mine = tuple(c for c in codes if script_split(package.code, c) == want)
        if not mine:
            notes.append(f"package {package.code}: no {want} scripts")
        packages.append(GtPackage(package.code, package.path, package.subject, mine))
    if not any(p.scripts for p in packages):
        notes.append(f"no {want} scripts found")
    return packages, notes
