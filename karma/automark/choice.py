"""ChoiceMarker: marks a multiple-choice answer, and only when the one letter read is clearly the correct one."""
from __future__ import annotations

import re
import time
from fractions import Fraction

from karma.contracts.marking import MarkRequest, MarkResult, StepAward

from .confidence import clamp01
from .maths import _box, _clip
from .protocols import AnswerReader

MODEL = "karma-choice-marker"
MODEL_VERSION = "choice-marker-1"
# Provisional and uncalibrated. On 25 real handwritten answers PP-OCRv5 read 21 letters, all correctly, at 0.56 to
# 0.92, so the 0.99 used for maths would refer every one. 0.60 keeps 19 of those 21. No misread letter has been seen
# yet, so this value says nothing about how often one would pass; measured data must replace it.
CHOICE_THRESHOLD = 0.60

_ASCII = str.maketrans("（）．：。", "().:.")
_NUMBER = r"\(?\d{1,2}"
_WORD = r"(?:ans(?:wer)?|opt(?:ion)?)"
_LABEL = r"an(?:s|g|st)?\d{1,3}"          # "Ans 13." as the reader returns it: Ans11., An83, Ang12., Anst5.
_SEP = r"[\s.,:°)]"
_LINE = re.compile(
    rf"(?:{_LABEL}{_SEP}*(?=\()|{_WORD}{_SEP}*(?:{_NUMBER}{_SEP}+)?|{_NUMBER}{_SEP}*(?=\()|{_NUMBER}\s*[.):]{_SEP}*|[\s.°]*)"
    r"(?:\([\s.]*(?P<a>[a-d])[\s.]*\)[\s.]*(?P<value>.*)|(?P<b>[a-d])\s*[.)][\s.]*(?P<value2>.*)|(?P<c>[a-d]))\s*",
    re.I)
_ONLY_NUMBER = re.compile(rf"{_LABEL}[\s.:]*|(?:{_WORD}|q(?:uestion)?)?[\s.]*\d{{1,2}}\s*[.):]\s*|{_WORD}[\s.:]*", re.I)


def _plain(text: str) -> str:
    """Option value without the spacing, brackets and degree sign that readers often drop."""
    return re.sub(r"[\s()°]+", "", text.translate(_ASCII)).rstrip(".").casefold()


def split_line(line: str) -> tuple[str, str] | None:
    """(option letter, text after it) for `B`, `3. (b)`, `Ans: B` or `(B) 45°`; None for any other line."""
    m = _LINE.fullmatch(line.translate(_ASCII).strip()) if len(line) <= 200 else None
    return ((m["a"] or m["b"] or m["c"]).upper(), m["value"] or m["value2"] or "") if m else None


class ChoiceMarker:
    def __init__(self, reader: AnswerReader | None = None, *, threshold: float = CHOICE_THRESHOLD,
                 text_confidence: float = 1.0, max_lines: int = 20) -> None:
        if not 0.0 <= threshold <= 1.0 or not 0.0 <= text_confidence <= 1.0:
            raise ValueError("threshold and text_confidence must be between 0 and 1")
        self.reader, self.threshold, self.text_confidence, self.max_lines = reader, threshold, text_confidence, max_lines

    @staticmethod
    def _precheck(req: MarkRequest) -> str:
        if req.or_group is not None:
            return "OR group: the teacher chooses the alternative"
        if req.subject == "english":
            return "English is marked by the teacher"
        if len(req.steps) != 1 or req.steps[0].kind != "mcq":
            return "not a single multiple-choice step"
        if req.steps[0].marks != req.max_marks:
            return "step marks do not sum to the question maximum"
        if not req.steps[0].accepted or not re.fullmatch(r"\(?[a-d]\)?", req.steps[0].accepted[0].strip(), re.I):
            return "the scheme's first accepted value must be one option letter, A to D"
        return ""

    def _lines(self, req: MarkRequest):
        """(text, confidence, box) per line, the source name, and a reason when no lines can be had."""
        if req.answer_text is not None and req.answer_text.strip():
            return [(t, self.text_confidence, None) for t in req.answer_text.splitlines() if t.strip()], "text", ""
        if not req.answer_image:
            return [], "", "no answer supplied"
        if self.reader is None:
            return [], "", "no reader configured"
        try:
            lines = []
            for r in self.reader.read(req.answer_image):
                if not isinstance(r.text, str):
                    raise TypeError("reader text must be str")
                # one weak character is enough to change the letter, so the weakest one counts in full
                conf = r.confidence if r.min_conf is None else min(r.confidence, r.min_conf)
                lines.append((r.text, clamp01(conf), _box(r.box)))
            return lines, getattr(self.reader, "name", "reader"), ""
        except Exception:                       # untrusted image or missing model: never a mark
            return [], "", "reader unavailable"

    def mark(self, req: MarkRequest) -> MarkResult:
        t0 = time.perf_counter()
        reason = self._precheck(req)
        lines, source = [], ""
        if not reason:
            lines, source, reason = self._lines(req)
        t1 = time.perf_counter()
        letter, conf, box = "", 0.0, None
        if not reason:
            letter, conf, box, reason = self._decide(req, lines)
        t2 = time.perf_counter()
        auto = not reason
        seen = _clip(" / ".join(t.strip() for t, _, _ in lines[:self.max_lines]))
        award = tuple(StepAward(s.id, s.marks if auto else Fraction(0),
                                f"option ({letter}) read: {seen}" if letter else f"refer: {seen or reason}",
                                conf, box) for s in req.steps)
        return MarkResult(
            req.question_id, "auto" if auto else "teacher", req.max_marks if auto else None, req.max_marks, conf, award,
            reason or f"option ({letter}) is clearly written and matches the scheme",
            f"{MODEL}+{source}" if source else MODEL, MODEL_VERSION, self.threshold,
            {"read": int((t1 - t0) * 1000), "check": int((t2 - t1) * 1000), "total": int((t2 - t0) * 1000)})

    def _decide(self, req: MarkRequest, lines) -> tuple[str, float, tuple | None, str]:
        """(letter, confidence, box, reason to refer). The reason is empty only for one clear, correct letter."""
        accepted = req.steps[0].accepted
        want, values = accepted[0].strip().strip("()").upper(), {_plain(v) for v in accepted[1:]}
        if len(lines) > self.max_lines:
            return "", 0.0, None, "too much writing for a multiple-choice answer: the teacher marks"
        found, beside, unread = [], [], False
        for text, conf, box in lines:
            hit = split_line(text)
            if hit:
                found.append((hit[0], conf, box))
                text = hit[1]
                if not text:
                    continue
            elif not found and _ONLY_NUMBER.fullmatch(text.translate(_ASCII).strip()):
                continue                        # a question number, but only before the letter
            beside.append(_plain(text))
            unread = unread or not beside[-1].strip("/.-")      # ink with no readable text, or empty brackets
        # All other writing must be the option's value; a fraction arrives as two lines, top and bottom. A
        # crossing-out, a second letter misread as a digit, `not (b)` or `P(A) = 1/2` is never ignored.
        unclear = unread or bool(beside) and "/".join(beside) not in values
        letters = {f[0] for f in found}
        if not found:
            return "", 0.0, None, "no option letter could be read: the teacher marks"
        if len(letters) > 1:
            return "", 0.0, None, f"several options read ({', '.join(sorted(letters))}): the teacher marks"
        letter, conf, box = min(found, key=lambda f: f[1])
        if unclear:
            return letter, conf, box, "other writing beside the option letter: the teacher marks"
        if letter != want:
            return letter, conf, box, f"option ({letter}) read, the scheme says ({want}): the teacher checks"
        if conf < self.threshold:
            return letter, conf, box, "confidence below threshold: the teacher marks"
        return letter, conf, box, ""
