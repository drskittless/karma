"""MathsMarker: marks maths answers from text or a read image, and only when every step is evidenced."""
from __future__ import annotations

import re
import time
from dataclasses import replace
from fractions import Fraction

from karma.contracts.marking import MarkRequest, MarkResult, StepAward
from karma.scoring import maths
from karma.scoring.latex import try_linear

from .confidence import DEFAULT_THRESHOLD, clamp01, line_confidence, question_confidence
from .protocols import AnswerReader

MODEL = "karma-maths-marker"
MODEL_VERSION = "maths-marker-3"
CHECK_SECONDS = 5.0                         # per answer: untrusted text must not keep the checker busy for hours
_KINDS = ("maths_value", "maths_expr")
_EV, _NOT, _REF = maths.Status.EVIDENCED, maths.Status.NOT_EVIDENCED, maths.Status.REFER


class _OutOfTime(Exception):
    """Checking took too long. The whole question is referred: a skipped line could hide a contradiction."""


def _clip(text: str) -> str:
    return text if len(text) <= 200 else text[:199] + "…"


# Units are read only when a scheme value carries one (`616 cm^2`). Two-letter units become one symbol each, so 5 cm,
# 5 mm and 5 m all differ; the checker refuses longer names. One-letter units are ordinary letters.
_UNITS = {"mm": "u_90001", "cm": "u_90002", "km": "u_90003", "kg": "u_90004"}
_HAS_UNIT = re.compile(r"[\d)}]\s*(?:mm|cm|km|kg|m|s|g)(?![A-Za-z])")
_UNIT = re.compile(r"(?<=[\d)}])(?:\\[,;: ]|[\s~])*"
                   r"(?:\\(?:mathrm|text)\s*\{[\s~]*(mm|cm|km|kg|m|s|g)\s*\}|(mm|cm|km|kg)(?![A-Za-z]))")
# `5 m 30 cm` would be multiplied out and equal `30 m 5 cm`; `616 m m` may be a badly read `616 mm`
_ONE = r"(?:u_\{?9000[1-4]\}?|[msg])"
_MIXED = re.compile(rf"(?<![A-Za-z\\])(?:u_\{{?9000[1-4]\}}?\d|{_ONE}\s+(?:\d|{_ONE}(?![A-Za-z])))")
_LAST_UNIT = re.compile(r"(?<=[\d)])\s*(?:u_9000[1-4]|[msg])(?:\^\d)?\s*$")
_ONLY_UNIT = re.compile(r"\W*(?:mm|cm|km|kg|m|s|g)\W*[23]?\W*", re.I)


def _units(text):
    """Text with its units as symbols; empty, so unreadable, when units are mixed."""
    if not isinstance(text, str):
        return text
    symbol = {u: f"u_{{{v[2:]}}}" for u, v in _UNITS.items()} if any(c in text for c in "\\{$") else _UNITS    # LaTeX needs braces
    text = _UNIT.sub(lambda m: " " + symbol.get(m[1] or m[2], m[1]), text)
    return "" if _MIXED.search(text) else text


def _shown(text: str) -> str:
    for unit, symbol in _UNITS.items():
        text = re.sub(rf"\s*{symbol}(?!\d)", f" {unit}", text[:400])
    return text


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


_LABEL = re.compile(r"^(?:ans(?:wer)?|hence|so|thus|therefore|∴|⇒|=>)[\s:.=]*", re.I)


def _says_something(text: str) -> bool:
    """Could this text state a value? Any digit, fraction sign, pi, infinity or equals sign counts."""
    return any(ch.isnumeric() or ch in "=π∞\\" for ch in text) or bool(_ONLY_UNIT.fullmatch(text))


def _solution(line: str):
    """(symbol, number) when the line states a value for one unknown, such as `x = 5` or `x = 10/2 = 5`."""
    try:
        parts = [p.value for p in maths.parse_chain(line)]
        if len(parts) > 1 and parts[0].is_Symbol and all(p.is_number for p in parts[1:]):
            return parts[0], parts[-1]
    except Exception:
        pass
    return None


def _agrees(line: str, solution) -> bool | None:
    """Does the stated solution satisfy this equation? None when other unknowns are left or it cannot be checked."""
    try:
        parts = [p.value for p in maths.parse_chain(line)]
        if solution is None or len(parts) < 2:
            return None
        parts = [p.subs(*solution) for p in parts]
        if any(p.free_symbols for p in parts):
            return None
        # exact for rationals: maths.equal treats differences under 1e-20 as equal
        return all(a == b if a.is_Rational and b.is_Rational else maths.equal(a, b) for a, b in zip(parts, parts[1:]))
    except Exception:
        return None


def _box(box):
    ok = (isinstance(box, tuple) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)
          and 0 <= box[0] <= box[2] <= 1 and 0 <= box[1] <= box[3] <= 1)
    return tuple(float(v) for v in box) if ok else None


class MathsMarker:
    def __init__(self, reader: AnswerReader | None = None, *, threshold: float = DEFAULT_THRESHOLD,
                 text_confidence: float = 1.0, max_lines: int = 60, suggest: bool = False) -> None:
        if not 0.0 <= threshold <= 1.0 or not 0.0 <= text_confidence <= 1.0:
            raise ValueError("threshold and text_confidence must be between 0 and 1")
        self.reader, self.threshold, self.text_confidence, self.max_lines = reader, threshold, text_confidence, max_lines
        self.suggest = suggest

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
                if any(_LAST_UNIT.search(v) and maths.parse(v).value == 0 for v in s.accepted if isinstance(v, str)):
                    return f"step {s.id}: zero with a unit is not checkable"        # 0 cm would equal 0 kg
                for text in (*s.accepted, *([s.check_method] if s.check_method else [])):
                    maths.parse(text)
            except Exception:
                return f"step {s.id} scheme value is not checkable"
        return ""

    def _lines(self, req: MarkRequest, clean) -> tuple[list[tuple[str, float, tuple | None, str]], str, str]:
        """(text, confidence, box, text as read) per line, the source name, and a reason when no lines can be had."""
        if req.answer_text is not None and req.answer_text.strip():
            raw = req.answer_text.splitlines()
            lines = [(try_linear(clean(t)) if any(c in t for c in "\\{$") else clean(t).strip(), self.text_confidence, None, t)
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
        return ([(try_linear(clean(r.text)) if r.latex else clean(r.text).strip(), line_confidence(r.confidence, r.min_conf), _box(r.box), r.text or "")
                 for r in readings],
                getattr(self.reader, "name", "reader"), "")

    def mark(self, req: MarkRequest) -> MarkResult:
        t0 = time.perf_counter()
        with_units = any(isinstance(v, str) and _HAS_UNIT.search(v) for s in req.steps for v in s.accepted)
        clean = _units if with_units else lambda text: text
        if with_units:
            req = replace(req, steps=tuple(replace(s, accepted=tuple(map(_units, s.accepted)),
                                                   check_method=_units(s.check_method)) for s in req.steps))
        reason = self._precheck(req)
        if reason:
            return self._teacher(req, reason)
        lines, source, reason = self._lines(req, clean)
        t1 = time.perf_counter()
        model = f"{MODEL}+{source}" if source else MODEL
        ms = lambda a, b: int((b - a) * 1000)
        if reason or not lines or len(lines) > self.max_lines or not any(_parses(t.removeprefix("=")) for t, *_ in lines):
            return self._teacher(req, reason or "answer not readable as checkable maths", model,
                                 timings={"read": ms(t0, t1), "check": 0, "total": ms(t0, t1)})
        try:
            awards, status = self._check(req, lines, clean)
        except _OutOfTime:
            t2 = time.perf_counter()
            return self._teacher(req, "too much to check in the time allowed", model,
                                 timings={"read": ms(t0, t1), "check": ms(t1, t2), "total": ms(t0, t2)})
        conf = question_confidence(a.confidence for a in awards)
        t2 = time.perf_counter()
        timings = {"read": ms(t0, t1), "check": ms(t1, t2), "total": ms(t0, t2)}
        if all(s is _EV for s in status.values()) and conf >= self.threshold:
            return MarkResult(req.question_id, "auto", req.max_marks, req.max_marks, conf, tuple(awards),
                              "every step evidenced above the threshold", model, MODEL_VERSION, self.threshold,
                              timings)
        why = "confidence below threshold" if all(s is _EV for s in status.values()) else "a step is not evidenced"
        total = sum((a.awarded for a in awards), Fraction(0))
        # A step counts as missing only when every line could be read; otherwise it may be in the unread part.
        all_read = all(_parses(t.removeprefix("=")) and c >= self.threshold for t, c, *_ in lines)
        if self.suggest and total > 0 and _REF not in status.values() and (_NOT not in status.values() or all_read):
            return MarkResult(req.question_id, "teacher", total, req.max_marks, conf, tuple(awards),
                              why + ": the teacher marks", model, MODEL_VERSION, self.threshold, timings)
        zero = tuple(StepAward(a.step_id, Fraction(0), a.evidence, a.confidence, a.box) for a in awards)
        return self._teacher(req, why + ": the teacher marks", model, zero, conf, timings)

    def _check(self, req: MarkRequest, lines, clean):
        """Per-step awards (full marks when evidenced; the caller zeroes them on a teacher route) and statuses."""
        steps = req.steps
        raw = [r for *_, r in lines]
        lines = [(t[1:].strip() if t.startswith("=") else t, c, b) for t, c, b, _ in lines]   # "=118" continues the line above
        cache, deadline = {}, time.monotonic() + CHECK_SECONDS

        def in_time():
            if time.monotonic() > deadline:
                raise _OutOfTime

        def verdict(i, value, method):
            key = (i, value, method)
            if key not in cache:
                in_time()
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
                mine, solution = _symbols(lines[i][0]), _solution(lines[i][0])
                first = min(h[1] for h in hits)

                def conflicts(j):           # an unexplained line that disagrees with the evidencing line
                    in_time()
                    theirs = _symbols(lines[j][0])
                    if j > first:               # `120`, `h = 120`, `120 m`, `2x+1 = 11`: it may be the final answer
                        return bool(mine & theirs) or not theirs or _says_something(raw[j]) or lines[j][1] < self.threshold
                    if clean is _units and _LAST_UNIT.search(lines[j][0]):          # `17.5 kg`, then `17.5`
                        number = _LAST_UNIT.sub("", lines[j][0])
                        if any(_verify(number, v, "") is _EV for v in s.accepted):
                            return True
                    if not mine & theirs:
                        return False
                    # 2x = 10 before x = 5 is working; 2x = 12 before x = 5 is a contradiction
                    return not (_agrees(lines[j][0], solution) and lines[j][1] >= self.threshold)

                def unknown(j):             # a later line nobody can check that may state another final answer
                    if j <= first or explained[j] or unexplained[j]:
                        return False
                    bare = clean(_LABEL.sub("", raw[j].strip(), count=1))
                    for v in {v for t in steps for v in t.accepted}:
                        in_time()
                        if _verify(bare, v, "") is _EV:
                            return False        # "answer 118" repeats the accepted value
                    return _says_something(raw[j]) or lines[j][1] < self.threshold

                clash = next((j for j in range(len(lines)) if unexplained[j] and conflicts(j)), None)
                unsure = next((j for j in range(len(lines)) if unknown(j)), None)
                if clash is not None:
                    status[s.id], found[s.id] = _REF, (f"{lines[clash][0]} disagrees with {lines[i][0]}", 0.0, None)
                elif unsure is not None:
                    status[s.id], found[s.id] = _REF, (f"cannot check the later line {raw[unsure].strip()}", 0.0, None)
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
                            _clip(_shown(f"{label[status[s.id]]}: {found[s.id][0]}")), clamp01(found[s.id][1]),
                            found[s.id][2]) for s in steps]
        return awards, status
