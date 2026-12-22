"""Mark a folder of real answer photos and compare with the marks a teacher gave. Prints only; saves nothing.

    python scripts/compare_answers.py <folder>

The folder holds the photos and `answers.json`, a list with one entry per answer:
    {"image": "q5.jpg", "kind": "mcq", "accepted": ["B", "23"], "marks": "1", "expected": "1"}
    {"image": "q7.png", "steps": [{"kind": "maths_value", "accepted": ["17.5 cm"], "marks": "2"}], "expected": "3/2"}
`expected` is the teacher's mark. Keep the folder outside the repository: it is student data.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from karma.contracts import MarkRequest, SchemeStep, validate_result       # noqa: E402

HEADINGS = {"right": "marked, same as the teacher", "wrong": "marked, DIFFERENT from the teacher", "teacher": "sent to a teacher"}


def to_request(entry: dict, folder: Path) -> MarkRequest:
    steps = tuple(SchemeStep(f"S{i}", s.get("description", "step"), Fraction(s["marks"]), s["kind"], tuple(s["accepted"]))
                  for i, s in enumerate(entry.get("steps") or [entry], 1))
    image = (folder / entry["image"]).resolve()
    if not image.is_relative_to(folder):
        raise ValueError(f"{entry['image']} is outside the folder")
    return MarkRequest(entry["image"], "maths", entry.get("question", "question"), sum((s.marks for s in steps), Fraction(0)),
                       steps, answer_image=image.read_bytes())


def compare(folder: Path, make_service, out=print) -> Counter:
    folder, counts = folder.resolve(), Counter()
    for entry in json.loads((folder / "answers.json").read_text(encoding="utf-8")):
        request, expected = to_request(entry, folder), Fraction(entry["expected"])
        result = make_service().mark(request)
        validate_result(request, result)
        kind = "teacher" if result.route == "teacher" else "right" if result.marks == expected else "wrong"
        counts[kind] += 1
        shown = "-" if kind == "teacher" else result.marks
        out(f"{kind:8} {entry['image']:20} teacher {expected}/{request.max_marks}  KARMA {shown}  {result.reason}")
    out(f"\n{sum(counts.values())} answers: " + ", ".join(f"{counts[k]} {text}" for k, text in HEADINGS.items()))
    return counts


def main() -> int:
    if len(sys.argv) != 2 or not (Path(sys.argv[1]) / "answers.json").is_file():
        print(__doc__)
        return 2
    folder = Path(sys.argv[1]).resolve()
    if folder.is_relative_to(ROOT):
        print("Keep the answers outside the repository: they are student data and the repository is public.")
        return 2
    from karma_web.config import Settings
    from karma_web.marking_service import QuestionService
    settings = Settings()
    return 1 if compare(folder, lambda: QuestionService(settings))["wrong"] else 0


if __name__ == "__main__":
    sys.exit(main())
