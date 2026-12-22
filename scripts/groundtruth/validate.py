"""Validate ground-truth files without changing them.

    python scripts/groundtruth/validate.py [path]     # a marks.csv, a scheme.json, or a set folder holding them
Prints counts and row-numbered errors only (never student text); exits 1 when any file is invalid, 2 on a bad path.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from eval.groundtruth import GroundTruthError, blank_count, human_agreement, load_marks_csv, load_scheme, select_main_marks  # noqa: E402
from karma.marking.scheme import SchemeError                                                                           # noqa: E402


def check(path: Path) -> list[str]:
    """Validate one file; print its counts and return its errors."""
    try:
        if path.suffix == ".csv":
            items = load_marks_csv(path)
            agreement = human_agreement(items)
            chosen, notes = select_main_marks(items)
            print(f"{path.name}: {len(items)} rows, {len(chosen)} main-marker marks, {blank_count(items)} blank, "
                  f"{agreement[1] if agreement else 0} double-marked")
            print("".join(f"note: {n}\n" for n in notes), end="")
        else:
            scheme = load_scheme(path)
            print(f"{path.name}: scheme {scheme.set_id} {scheme.version}, {len(scheme.questions)} questions")
    except GroundTruthError as exc:
        return [f"{path.name}: {e}" for e in exc.errors]
    except (SchemeError, OSError, ValueError) as exc:
        return [f"{path.name}: {type(exc).__name__}: {exc}"]
    return []


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    target = Path(args[0]) if args else Path(".")
    if target.is_dir():
        files = [f for f in (target / "marks.csv", target / "scheme.json") if f.is_file()]
    else:
        files = [target] if target.is_file() else []
    if not files:
        print(f"error: nothing to validate at {target}", file=sys.stderr)
        return 2
    errors = [e for f in files for e in check(f)]
    print("\n".join(f"error: {e}" for e in errors))
    print(f"{len(files)} file(s), {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
