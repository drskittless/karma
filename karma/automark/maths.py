"""MathsMarker: marks maths answers from text or a read image, and only when every step is evidenced."""
from __future__ import annotations

import time
from fractions import Fraction

from karma.contracts.marking import MarkRequest, MarkResult, StepAward
from karma.scoring import maths
from karma.scoring.latex import try_linear

from .confidence import DEFAULT_THRESHOLD, clamp01, line_confidence, question_confidence
from .protocols import AnswerReader

MODEL = "karma-maths-marker"
MODEL_VERSION = "maths-marker-1"
_KINDS = ("maths_value", "maths_expr")
_EV, _NOT, _REF = maths.Status.EVIDENCED, maths.Status.NOT_EVIDENCED, maths.Status.REFER


def _clip(text: str) -> str:
    return text if len(text) <= 200 else text[:199] + "…"


def _verify(line: str, value: str, method: str) -> maths.Status:
    try:
        return maths.verify_step(line, value, method).status
    except Exception:                       # student text is untrusted: any failure means "refer", never a mark
        return _REF


def _symbols(line: str) -> set:
    try:
        return {s for p in maths.parse_chain(line) for s in p.value.free_symbols}
    except Exception:
        return set()


def _parses(line: str) -> bool:
    try:
        return bool(maths.parse_chain(line))
    except Exception:
        return False


def _final_is_number(line: str) -> bool:
    try:
        return bool(maths.parse_chain(line)[-1].value.is_number)
    except Exception:
        return False


def _box(box):
    ok = (isinstance(box, tuple) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)
          and 0 <= box[0] <= box[2] <= 1 and 0 <= box[1] <= box[3] <= 1)
    return tuple(float(v) for v in box) if ok else None


class MathsMarker:
    def __init__(self, reader: AnswerReader | None = None, *, threshold: float = DEFAULT_THRESHOLD,
                 text_confidence: float = 1.0, max_lines: int = 60) -> None:
        if not 0.0 <= threshold <= 1.0 or not 0.0 <= text_confidence <= 1.0:
            raise ValueError("threshold and text_confidence must be between 0 and 1")
        self.reader, self.threshold, self.text_confidence, self.max_lines = reader, threshold, text_confidence, max_lines

    def _teacher(self, req: MarkRequest, reason: str, model: str = MODEL, steps=(), conf: float = 0.0,
                 timings=None) -> MarkResult:
        evidence = {s.step_id: s for s in steps}
        awards = tuple(evidence.get(s.id) or StepAward(s.id, Fraction(0), _clip(f"refer: {reason}"), 0.0)
                       for s in req.steps)
        return MarkResult(req.question_id, "teacher", None, req.max_marks, clamp01(conf), awards, reason, model,
                          MODEL_VERSION, self.threshold, timings or {"read": 0, "check": 0, "total": 0})

    def _precheck(self, req: MarkRequest) -> str:
        if req.or_group is not None:
            return "OR group: the teacher chooses the alternative"
        if req.subject != "maths":
            return "not a maths question"
        if not req.steps or len({s.id for s in req.steps}) != len(req.steps):
            return "scheme steps missing or duplicated"
        if sum((s.marks for s in req.steps), Fraction(0)) != req.max_marks:
            return "step marks do not sum to the question maximum"
        for s in req.steps:
            if s.kind not in _KINDS:
                return f"step {s.id} is not a maths step"
            if not s.accepted:
                return f"step {s.id} has no accepted value"
            try:
                for text in (*s.accepted, *([s.check_method] if s.check_method else [])):
                    maths.parse(text)
            except Exception:
                return f"step {s.id} scheme value is not checkable"
        return ""

    def _lines(self, req: MarkRequest) -> tuple[list[tuple[str, float, tuple | None]], str, str]:
        """(text, confidence, box) per line, the source name, and a reason when no lines can be had."""
        if req.answer_text is not None and req.answer_text.strip():
            raw = req.answer_text.splitlines()
            lines = [(try_linear(t) if any(c in t for c in "\\{$") else t.strip(), self.text_confidence, None)
                     for t in raw if t.strip()]
            return lines, "text", ""
        if not req.answer_image:
            return [], "", "no answer supplied"
        if self.reader is None:
            return [], "", "no reader configured"
        try:
            readings = list(self.reader.read(req.answer_image))
        except Exception:
            return [], "", "reader unavailable"
        return ([(try_linear(r.text) if r.latex else r.text.strip(), line_confidence(r.confidence, r.min_conf), _box(r.box)) for r in readings],
                getattr(self.reader, "name", "reader"), "")

    def mark(self, req: MarkRequest) -> MarkResult:
        t0 = time.perf_counter()
        reason = self._precheck(req)
        if reason:
            return self._teacher(req, reason)
        lines, source, reason = self._lines(req)
        t1 = time.perf_counter()
        model = f"{MODEL}+{source}" if source else MODEL
        ms = lambda a, b: int((b - a) * 1000)
        if reason or not lines or len(lines) > self.max_lines or not any(_parses(t) for t, _, _ in lines):
            return self._teacher(req, reason or "answer not readable as checkable maths", model,
                                 timings={"read": ms(t0, t1), "check": 0, "total": ms(t0, t1)})
        awards, status = self._check(req, lines)
        conf = question_confidence(a.confidence for a in awards)
        t2 = time.perf_counter()
        timings = {"read": ms(t0, t1), "check": ms(t1, t2), "total": ms(t0, t2)}
        if all(s is _EV for s in status.values()) and conf >= self.threshold:
            return MarkResult(req.question_id, "auto", req.max_marks, req.max_marks, conf, tuple(awards),
                              "every step evidenced above the threshold", model, MODEL_VERSION, self.threshold,
                              timings)
        why = "confidence below threshold" if all(s is _EV for s in status.values()) else "a step is not evidenced"
        zero = tuple(StepAward(a.step_id, Fraction(0), a.evidence, a.confidence, a.box) for a in awards)
        return self._teacher(req, why + ": the teacher marks", model, zero, conf, timings)

    def _check(self, req: MarkRequest, lines):
        """Per-step awards (full marks when evidenced; the caller zeroes them on a teacher route) and statuses."""
        steps = req.steps
        lines = [(t[1:].strip() if t.startswith("=") else t, c, b) for t, c, b in lines]   # "=118" continues the line above
        cache = {}

        def verdict(i, value, method):
            key = (i, value, method)
            if key not in cache:
                cache[key] = _verify(lines[i][0], value, method)
            return cache[key]

        explained = [any(verdict(i, v, "") is _EV for s in steps for v in s.accepted) for i in range(len(lines))]
        unexplained = [not explained[i] and any(verdict(i, v, "") is _NOT for s in steps for v in s.accepted)
                       for i in range(len(lines))]
        status, found = {}, {}
        for s in steps:
            hits = [(lines[i][1], i, v) for i in range(len(lines)) if lines[i][0] for v in s.accepted
                    if verdict(i, v, s.check_method) is _EV]
            if hits:
                conf, i, v = max(hits, key=lambda h: (h[0], -h[1]))
                mine = _symbols(lines[i][0])
                first = min(h[1] for h in hits)

                def conflicts(j):           # an unexplained line that disagrees with the evidencing line
                    theirs = _symbols(lines[j][0])
                    if mine & theirs:
                        return True
                    # a later line stating another final value: bare/numeric, or labelled when the answer was unlabelled
                    return j > first and (not theirs or (not mine and _final_is_number(lines[j][0])))

                clash = next((j for j in range(len(lines)) if unexplained[j] and conflicts(j)), None)
                if clash is not None:
                    status[s.id], found[s.id] = _REF, (f"{lines[clash][0]} disagrees with {lines[i][0]}", 0.0, None)
                else:
                    status[s.id], found[s.id] = _EV, (lines[i][0], conf, lines[i][2])
                continue
            nots = [(lines[i][1], lines[i][0]) for i in range(len(lines)) if lines[i][0] for v in s.accepted
                    if verdict(i, v, s.check_method) is _NOT]
            if nots:
                conf, text = max(nots)
                status[s.id], found[s.id] = _NOT, (text, conf, None)
            else:
                status[s.id], found[s.id] = _REF, ("no line could be checked", 0.0, None)
        for s in steps:                     # a required step must be evidenced unless the scheme carries forward
            missing = [r for r in s.requires if status.get(r) is not _EV]
            if status[s.id] is _EV and missing and not s.carry_forward:
                status[s.id] = _NOT
                found[s.id] = (f"requires {', '.join(missing)}", found[s.id][1], None)
        label = {_EV: "evidenced", _NOT: "not evidenced", _REF: "refer"}
        awards = [StepAward(s.id, s.marks if status[s.id] is _EV else Fraction(0),
                            _clip(f"{label[status[s.id]]}: {found[s.id][0]}"), clamp01(found[s.id][1]),
                            found[s.id][2]) for s in steps]
        return awards, status
