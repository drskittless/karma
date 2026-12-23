"""Validate ground-truth files without changing them.

    python scripts/groundtruth/validate.py [path]
        path: a package folder, the `packages` folder holding several, or one marks.csv / marks_second.csv / scheme.json /
        regions.json / package.json
Checks a package against docs/team/PHASE2_SPLIT.md section 3. Prints counts and row-numbered errors only (never student
text); exits 1 when any file is invalid, 2 on a bad path. It reads every script's rows, so run it on your own data.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from eval.groundtruth import (CODE, GroundTruthError, counts, human_agreement, load_marks_csv, load_package,  # noqa: E402
                              load_regions, load_scheme)
from eval.thresholds import script_split                                                                  # noqa: E402
from karma.marking.scheme import SchemeError                                                              # noqa: E402


def _errors(exc: Exception, name: str) -> list[str]:
    if isinstance(exc, GroundTruthError):
        return [f"{name}: {e}" for e in exc.errors]
    return [f"{name}: {type(exc).__name__}: {exc}"]


def check_package(path: Path) -> list[str]:
    """Validate a whole package: every file, and that marks, regions, scripts and scheme agree. Returns the errors."""
    try:
        package = load_package(path)
    except GroundTruthError as exc:
        return _errors(exc, path.name)
    errors: list[str] = []
    scripts_dir = path / "scripts"
    pdfs = {f.stem for f in scripts_dir.glob("*.pdf")} if scripts_dir.is_dir() else set()
    if any(not CODE.fullmatch(code) for code in pdfs):
        errors.append("scripts/: a PDF name uses characters other than letters, digits, '-' and '_'")
        pdfs = {code for code in pdfs if CODE.fullmatch(code)}
    if not (path / "question_paper.pdf").is_file():
        errors.append("question_paper.pdf is missing")
    items, regions, scheme = [], {}, None
    try:
        items = load_marks_csv(path / "marks.csv", package.code)
    except (GroundTruthError, OSError, ValueError) as exc:
        errors += _errors(exc, "marks.csv")
    try:
        regions = load_regions(path / "regions.json")
    except (GroundTruthError, OSError) as exc:
        errors += _errors(exc, "regions.json")
    try:
        scheme = load_scheme(path / "scheme.json")
    except (SchemeError, OSError, ValueError, KeyError) as exc:
        errors += _errors(exc, "scheme.json")
    second = []
    if (path / "marks_second.csv").is_file():
        try:
            second = load_marks_csv(path / "marks_second.csv", package.code)
        except (GroundTruthError, OSError, ValueError) as exc:
            errors += _errors(exc, "marks_second.csv")
    n_missing_pdf = n_no_region = n_blank_region = n_unknown_q = 0
    known = {q.id for q in scheme.questions} if scheme else None
    for item in items:
        n_missing_pdf += item.script not in pdfs
        has_region = item.question_id in regions.get(item.script, {})
        n_no_region += item.mark is not None and not item.is_blank and not has_region
        n_blank_region += item.is_blank and has_region
        n_unknown_q += known is not None and item.question_id not in known
    for n, why in [(n_missing_pdf, "rows whose script has no PDF in scripts/"),
                   (n_no_region, "marked answers with no entry in regions.json"),
                   (n_blank_region, "blank answers that have a regions.json entry"),
                   (n_unknown_q, "rows whose question_id is not in scheme.json")]:
        if n:
            errors.append(f"{n} {why}")
    c = counts(items)
    sides = {s: sum(script_split(package.code, code) == s for code in pdfs) for s in ("calibration", "test")}
    agreement = human_agreement(items, second) if second else None
    print(f"{package.code} ({package.subject}): {len(pdfs)} scripts ({sides['calibration']} calibration, {sides['test']} test), "
          f"{c['rows']} rows, {c['marked']} marked, {c['blank']} blank, {c['no_mark']} with no agreed mark, "
          f"{agreement[1] if agreement else 0} double-marked")
    return errors


def check_file(path: Path) -> list[str]:
    """Validate one file on its own (a package folder gives more checks)."""
    try:
        if path.name == "package.json":
            package = load_package(path.parent)
            print(f"{package.code}: subject {package.subject}")
        elif path.name == "regions.json":
            regions = load_regions(path)
            print(f"{path.name}: {len(regions)} scripts, {sum(len(q) for q in regions.values())} answers with regions")
        elif path.suffix == ".csv":
            items = load_marks_csv(path, path.parent.name if CODE.fullmatch(path.parent.name) else "package")
            c = counts(items)
            print(f"{path.name}: {c['rows']} rows, {c['marked']} marked, {c['blank']} blank, {c['no_mark']} with no agreed mark")
        else:
            scheme = load_scheme(path)
            print(f"{path.name}: scheme {scheme.set_id} {scheme.version}, {len(scheme.questions)} questions")
    except (GroundTruthError, SchemeError, OSError, ValueError, KeyError) as exc:
        return _errors(exc, path.name)
    return []


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    target = Path(args[0]) if args else Path(".")
    if target.is_dir() and (target / "package.json").is_file():
        errors, n = check_package(target), 1
    elif target.is_dir() and any((p / "package.json").is_file() for p in target.iterdir() if p.is_dir()):
        packages = sorted(p for p in target.iterdir() if p.is_dir() and (p / "package.json").is_file())
        errors, n = [f"{p.name}: {e}" for p in packages for e in check_package(p)], len(packages)
    elif target.is_file():
        errors, n = check_file(target), 1
    else:
        print(f"error: nothing to validate at {target}", file=sys.stderr)
        return 2
    print("\n".join(f"error: {e}" for e in errors))
    print(f"{n} item(s), {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
