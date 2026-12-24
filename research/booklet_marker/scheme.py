"""Read an answer scheme into marking requests. Only scheme facts are read: question, steps, marks, accepted answers.

Two forms are accepted:
* The data set's `*_Assessment.json`. Only `question`, `criterion_id`, `expected`, `match` and `maximum` are read.
  Everything about a particular student (`observed`, `proposed`, `examiner`, `criterion_status`, ...) is ignored,
  so a scheme taken from one student's file never leaks that student's marks into another's.
* A plain scheme: {"questions": [{"question": "1", "marks": 1, "answer": "B"},
                                 {"question": "21", "marks": 2, "steps": [{"description": "...", "marks": 1,
                                                                          "accepted": ["11550 cm^2"]}]}]}
An `Option` criterion becomes one multiple-choice step. Other criteria become maths steps; without accepted values
they cannot be checked, so the maths marker sends them to the teacher before reading anything.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from fractions import Fraction

from karma.contracts.marking import MarkRequest, SchemeStep

_LETTER = re.compile(r"^\(?\s*([A-Da-d])\s*\)?$")


class SchemeError(ValueError):
    """The scheme cannot be used. The text says why and is shown on the page."""


@dataclass(frozen=True)
class Question:
    id: str                       # as written in the scheme, e.g. "22(i)"
    key: str                      # normalised for matching what students write, e.g. "22i"
    max_marks: Fraction
    steps: tuple[SchemeStep, ...]
    kind: str                     # "mcq" or "maths"

    def request(self, image: bytes) -> MarkRequest:
        return MarkRequest(self.id, "maths", f"Question {self.id}", self.max_marks, self.steps, answer_image=image)

    @property
    def checkable(self) -> bool:
        return self.kind == "mcq" or all(s.accepted for s in self.steps)


def key(label: str) -> str:
    """'22(i)' -> '22i', 'Q. 21 a' -> '21a', '7' -> '7'."""
    s = re.sub(r"[\s().\[\]]", "", str(label).lower())
    return re.sub(r"^q(?:no|ues|uestion)?", "", s)


def _marks(v, where: str) -> Fraction:
    try:
        f = Fraction(str(v))
    except (ValueError, TypeError, ZeroDivisionError):
        raise SchemeError(f"{where}: marks {v!r} is not a number") from None
    if f <= 0 or f > 100:
        raise SchemeError(f"{where}: marks must be above 0")
    return f


def load(data: bytes | str) -> list[Question]:
    try:
        doc = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        raise SchemeError("the scheme is not valid JSON") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("questions"), list):
        raise SchemeError('the scheme needs a "questions" list')
    qs = _from_criteria(doc) if isinstance(doc.get("criteria"), list) else _from_plain(doc["questions"])
    if not qs:
        raise SchemeError("the scheme has no questions")
    keys = [q.key for q in qs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        raise SchemeError(f"question numbers appear twice: {', '.join(dup)}")
    return qs


def _mcq(qid: str, sid: str, letter, marks: Fraction) -> Question:
    m = _LETTER.match(str(letter).strip())
    if not m:
        raise SchemeError(f"question {qid}: option answer {letter!r} is not A, B, C or D")
    step = SchemeStep(sid, f"option ({m[1].upper()})", marks, "mcq", (m[1].upper(),))
    return Question(qid, key(qid), marks, (step,), "mcq")


def _from_criteria(doc: dict) -> list[Question]:
    maxima = {}
    for q in doc["questions"]:
        if isinstance(q, dict) and "question" in q and q.get("maximum") is not None:
            maxima[str(q["question"])] = _marks(q["maximum"], f"question {q['question']}")
    groups: dict[str, list[dict]] = {}
    for c in doc["criteria"]:
        if not isinstance(c, dict) or "question" not in c:
            raise SchemeError("a criterion has no question number")
        groups.setdefault(str(c["question"]), []).append(c)
    out = []
    for qid, cs in groups.items():
        match = [str(c.get("match", "")).strip().lower() for c in cs]
        sid = lambda c, i: str(c.get("criterion_id") or f"{qid}-{i + 1}")
        if match == ["option"]:
            out.append(_mcq(qid, sid(cs[0], 0), cs[0].get("expected", ""), _marks(cs[0].get("maximum"), f"question {qid}")))
            continue
        steps = tuple(SchemeStep(sid(c, i), str(c.get("expected", ""))[:300], _marks(c.get("maximum"), f"question {qid}"),
                                 "maths_value", ()) for i, c in enumerate(cs))
        total = maxima.get(qid, sum((s.marks for s in steps), Fraction(0)))
        out.append(Question(qid, key(qid), total, steps, "maths"))
    return out


def _from_plain(items: list) -> list[Question]:
    out = []
    for q in items:
        if not isinstance(q, dict) or "question" not in q:
            raise SchemeError("each question needs a \"question\" number")
        qid = str(q["question"])
        marks = _marks(q.get("marks"), f"question {qid}")
        if "answer" in q:
            out.append(_mcq(qid, f"{qid}-1", q["answer"], marks))
            continue
        steps = []
        for i, s in enumerate(q.get("steps") or []):
            accepted = s.get("accepted") or []
            if not isinstance(accepted, list) or not all(isinstance(a, str) for a in accepted):
                raise SchemeError(f"question {qid}: \"accepted\" must be a list of answers")
            steps.append(SchemeStep(f"{qid}-{i + 1}", str(s.get("description", ""))[:300],
                                    _marks(s.get("marks"), f"question {qid}"), "maths_value", tuple(accepted)))
        if not steps:
            raise SchemeError(f"question {qid}: give an \"answer\" letter or a list of \"steps\"")
        out.append(Question(qid, key(qid), marks, tuple(steps), "maths"))
    return out
