"""MathsMarker: marks maths answers from text or a read image, and only when every step is evidenced."""
from __future__ import annotations

import re
import time
from fractions import Fraction

import sympy as sp

from karma.contracts.marking import MarkRequest, MarkResult, StepAward
from karma.scoring import maths
from karma.scoring.latex import try_linear

from .confidence import DEFAULT_THRESHOLD, clamp01, line_confidence, question_confidence
from .labels import Label, letter_steps, read_label, step_labels
from .protocols import AnswerReader

MODEL = "karma-maths-marker"
MODEL_VERSION = "maths-marker-4"
CHECK_SECONDS = 5.0                         # per answer: untrusted text must not keep the checker busy for hours
_KINDS = ("maths_value", "maths_expr")
_EV, _NOT, _REF = maths.Status.EVIDENCED, maths.Status.NOT_EVIDENCED, maths.Status.REFER


class _OutOfTime(Exception):
    """Checking took too long. The whole question is referred: a skipped line could hide a contradiction."""


def _clip(text: str) -> str:
    return text if len(text) <= 200 else text[:199] + "…"


# A unit is split off the end of a value and compared by name. It never enters the algebra, where 5 m 30 cm would be
# multiplied out and equal 30 m 5 cm. Units are looked for only when a scheme value ends in one (`616 cm^2`, `17.5 m`).
_GAP = r"(?:\\[,;: ]|\\q?quad|[\s~])*"
_NAME = r"(?:km\s*/\s*h|m\s*/\s*s|mm|cm|km|kg|[msgh])"
_POWER = r"(?:\s*\^\s*(?:\{\s*[23]\s*\}|[23]))?"
_WRAPPED = re.compile(rf"\\(?:mathrm|text|operatorname)\s*\{{[\s~]*({_NAME}{_POWER})[\s~]*\}}")
_SCHEME_VALUE = re.compile(rf"\s*(-?\d+(?:\.\d+)?(?:/\d+)?)(?:\s*(?=[mck][mg])|\s+)({_NAME}{_POWER})\s*")
_LAST_UNIT = re.compile(rf"(?<=[\d)}}]){_GAP}({_NAME}{_POWER})[\s.]*$")
_INNER_UNIT = re.compile(rf"[\d)}}]{_GAP}(?:mm|cm|km|kg)|(?:(?<!\^)(?<!\^\{{)\d|\)){_GAP}[msgh](?![A-Za-z])")
# scheme values that would be multiplied out: `5 m 30 s`, `2h 30m`, `12 m × 5 m`, `5 m (30 s)`
_MIXED_VALUE = re.compile(r"\d\s*[A-WYZa-wyz]\s+\d|\d\s*[msghlt]\s*[x×*·]\s*\d|\(\s*\d+\s*[msghlt]\s*\)")


def _name(unit: str) -> str:
    return re.sub(r"[\s{}]", "", unit)


def _scheme_value(text) -> tuple:
    """(value, unit) of an accepted value; the unit is None when it has none."""
    m = _SCHEME_VALUE.fullmatch(text) if isinstance(text, str) else None
    return (m[1], _name(m[2])) if m else (text, None)


def _split_unit(text: str) -> tuple[str, str | None, bool]:
    """(text without its last unit, that unit or None, whether another unit is left inside)."""
    text = text.strip().replace("²", "^2").replace("³", "^3")
    end = next((e for e in (r"\]", "$") if text.endswith(e)), "")
    body, unit = _WRAPPED.sub(r" \1", text.removesuffix(end)), None
    m = _LAST_UNIT.search(body)
    if m and not (len(_name(m[1])) == 1 and re.search(r"\^\s*(?:\d|\{[^{}]*\})$", body[:m.start()])):     # r^{2}h is algebra
        body, unit = body[:m.start()], _name(m[1])
    return body + end, unit, bool(_INNER_UNIT.search(body))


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
    return any(ch.isnumeric() or ch in "=π∞\\" for ch in text)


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


def _only_accepted(line: str, symbol, accepted) -> bool:
    """Is every real solution of this equation an accepted value? `(x-5)*(x-7) = 0` before `x = 5` may be wrong
    working or a lost root, so it is not proof of 5. Equations above degree 2 are left to the teacher."""
    try:
        values = [maths.parse_chain(v)[-1].value for v in accepted]
        parts, seen = [p.value for p in maths.parse_chain(line)], False
        for a, b in zip(parts, parts[1:]):
            poly = sp.Poly(sp.numer(sp.together(a - b)), symbol)
            if poly.is_zero:                    # the same thing written twice
                continue
            seen = True
            if poly.degree() > 2:
                return False
            if any(r.is_real is not False and not any(maths.equal(r, v) for v in values) for r in sp.roots(poly)):
                return False
        return seen
    except Exception:
        return False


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
            if any(isinstance(v, str) and _MIXED_VALUE.search(v) for v in s.accepted):
                return f"step {s.id} scheme value mixes units"
            if any(unit and not Fraction(value) for value, unit in map(_scheme_value, s.accepted)):
                return f"step {s.id} scheme value is zero with a unit"      # `0 L` would equal `0 cm`
            try:
                for text in (*(_scheme_value(v)[0] for v in s.accepted), *([s.check_method] if s.check_method else [])):
                    maths.parse(text)
            except Exception:
                return f"step {s.id} scheme value is not checkable"
        return ""

    def _lines(self, req: MarkRequest) -> tuple[list[tuple[str, float, tuple | None, str, bool]], str, str]:
        """(text, confidence, box, text as read, is it LaTeX) per line, the source name, and a reason when there are none."""
        if req.answer_text is not None and req.answer_text.strip():
            raw = req.answer_text.splitlines()
            latex = [any(c in t for c in "\\{$") for t in raw]
            return [(try_linear(t) if tex else t.strip(), self.text_confidence, None, t, tex)
                    for t, tex in zip(raw, latex) if t.strip()], "text", ""
        if not req.answer_image:
            return [], "", "no answer supplied"
        if self.reader is None:
            return [], "", "no reader configured"
        try:
            readings = list(self.reader.read(req.answer_image))
        except Exception:
            return [], "", "reader unavailable"
        return ([(try_linear(r.text) if r.latex else r.text.strip(), line_confidence(r.confidence, r.min_conf),
                  _box(r.box), r.text or "", bool(r.latex))
                 for r in readings],
                getattr(self.reader, "name", "reader"), "")

    def mark(self, req: MarkRequest) -> MarkResult:
        t0 = time.perf_counter()
        reason = self._precheck(req)
        if reason:
            return self._teacher(req, reason)
        lines, source, reason = self._lines(req)
        units, mixed = [None] * len(lines), False
        with_units = any(_scheme_value(v)[1] for s in req.steps for v in s.accepted)
        if with_units:
            split = [_split_unit(raw) for *_, raw, _ in lines]
            units, mixed = [u for _, u, _ in split], any(m for *_, m in split)
            lines = [(try_linear(body) if tex else body.strip(), c, b, raw, tex)
                     for (body, *_), (_, c, b, raw, tex) in zip(split, lines)]
        labels, names = [], step_labels(req)
        for n, (_, c, b, raw, tex) in enumerate(lines):
            label = read_label(raw, tex, names, labels[-1] if labels else Label())
            text = _split_unit(label.line)[0] if with_units else label.line
            text = try_linear(text) if tex else text.strip()
            if text and _solution(text) is not None:                    # `Area = 100` is read as `A = 100`
                lines[n] = (text, c, b, raw, tex)
            else:
                label = label._replace(line="")
                if label.steps and not label.unclear:                   # a heading, or a formula such as `SI = PRT/100`
                    lines[n] = ("", c, b, raw, tex)
            labels.append(label)
        letters = letter_steps([(t, raw) for t, _, _, raw, _ in lines], labels, names)
        t1 = time.perf_counter()
        model = f"{MODEL}+{source}" if source else MODEL
        ms = lambda a, b: int((b - a) * 1000)
        if reason or not lines or len(lines) > self.max_lines or not any(_parses(t.removeprefix("=")) for t, *_ in lines):
            return self._teacher(req, reason or "answer not readable as checkable maths", model,
                                 timings={"read": ms(t0, t1), "check": 0, "total": ms(t0, t1)})
        if mixed:
            return self._teacher(req, "several units on one line: the teacher marks", model,
                                 timings={"read": ms(t0, t1), "check": 0, "total": ms(t0, t1)})
        try:
            awards, status = self._check(req, lines, units, labels, letters)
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

    def _check(self, req: MarkRequest, lines, units, labels, letters):
        """Per-step awards (full marks when evidenced; the caller zeroes them on a teacher route) and statuses."""
        steps = req.steps
        raw = [r for *_, r, _ in lines]
        wanted = {v: _scheme_value(v) for s in steps for v in s.accepted}
        with_units = any(unit for _, unit in wanted.values())
        # `500` after `5 m` is no repeat when the step accepts `5 m` or `500 cm`
        one_unit = {v for s in steps if len({wanted[v][1] for v in s.accepted} - {None}) < 2 for v in s.accepted}
        lines = [(t[1:].strip() if t.startswith("=") else t, c, b) for t, c, b, *_ in lines]   # "=118" continues the line above
        cache, deadline = {}, time.monotonic() + CHECK_SECONDS

        def in_time():
            if time.monotonic() > deadline:
                raise _OutOfTime

        def number(i, value, method):       # the verdict on the value alone, whatever the units say
            key = (i, value, method)
            if key not in cache:
                in_time()
                cache[key] = _verify(lines[i][0], wanted[value][0], method)
            return cache[key]

        def verdict(i, value, method):
            found, unit = number(i, value, method), wanted[value][1]
            if units[i] == unit or found is not _EV:
                return found
            return _REF if units[i] is None else _NOT       # `616` for `616 cm^2` is unclear, `616 m^2` is wrong

        def fits(unit, value):              # `44 × 14` is good working for `616 cm^2`, though it does not prove it
            return unit == wanted[value][1] or (unit is None and value in one_unit)

        def about(i, s):                    # `Amount = 1200` says nothing about the interest, whatever its value
            named = labels[i].steps or letters[i]       # after `Interest = 1200`, `I` is the interest too
            return not named or s.id in named

        def proves(i, s):                   # a letter that stands for two labelled steps proves neither
            return about(i, s) and len(letters[i]) < 2

        shown = [f"{t} {u}" if u else t for (t, *_), u in zip(lines, units)]
        shown = [label.written + t[1:] if label.line else t for label, t in zip(labels, shown)]
        explained = [any(about(i, s) and fits(units[i], v) and number(i, v, "") is _EV for s in steps for v in s.accepted)
                     for i in range(len(lines))]
        unexplained = [not explained[i] and (bool(labels[i].line) or any(verdict(i, v, "") is _NOT for s in steps for v in s.accepted))
                       for i in range(len(lines))]
        status, found = {}, {}
        for s in steps:
            hits = [(lines[i][1], i, v) for i in range(len(lines)) if lines[i][0] and proves(i, s) for v in s.accepted
                    if verdict(i, v, s.check_method) is _EV]
            if hits:
                conf, i, v = max(hits, key=lambda h: (h[0], -h[1]))
                mine, solution = _symbols(lines[i][0]), _solution(lines[i][0])
                first = min(h[1] for h in hits)

                def conflicts(j):           # an unexplained line that disagrees with the evidencing line
                    in_time()
                    theirs = _symbols(lines[j][0])
                    if units[j] and not re.match("[ckm][mg]", units[j]):    # the h of `12 = 3h` may be the unknown
                        theirs = theirs | _symbols(units[j])
                    if j > first:               # `120`, `h = 120`, `120 m`, `2x+1 = 11`: it may be the final answer
                        return with_units or bool(mine & theirs) or not theirs or s.id in letters[j] or _says_something(raw[j]) or lines[j][1] < self.threshold
                    if s.id in labels[j].steps:     # `Area = 90`, then `100`
                        return True
                    if s.id in letters[j] and (any(str(x).isupper() for x in theirs)    # `a = 10` may be a side of the area
                                               or any(_verify(side, wanted[v][0], "") is _EV for side in lines[j][0].split("=")
                                                      for o in steps if o is not s for v in o.accepted)):
                        return True
                    if units[j] and any(number(j, v, "") is _EV for v in s.accepted):       # `17.5 kg`, then `17.5`
                        return True
                    if not mine & theirs:
                        return False
                    # 2x = 10 before x = 5 is working; 2x = 12 before x = 5 is a contradiction
                    return not (units[j] in (None, units[i]) and _agrees(lines[j][0], solution) and lines[j][1] >= self.threshold
                                and _only_accepted(lines[j][0], solution[0], {value for value, _ in wanted.values()}))

                def unknown(j):             # a later line nobody can check that may state another final answer
                    if j <= first or explained[j] or unexplained[j]:
                        return False
                    if labels[j].steps and s.id not in labels[j].steps and not labels[j].unclear:
                        return False            # `Amount = P + SI` says nothing about the interest
                    bare = _LABEL.sub("", raw[j].strip(), count=1)
                    unit = None
                    if with_units:
                        bare, unit, _ = _split_unit(bare)
                    for value in wanted:
                        in_time()
                        if fits(unit, value) and _verify(bare, wanted[value][0], "") is _EV:
                            return False        # "answer 118" repeats the accepted value
                    if with_units and any(ch.isalnum() or ch == "%" for ch in raw[j]):
                        return True             # `kg` or `inches` alone may belong to the answer above
                    return _says_something(raw[j]) or lines[j][1] < self.threshold

                clash = next((j for j in range(len(lines)) if unexplained[j] and conflicts(j)), None)
                unsure = next((j for j in range(len(lines)) if unknown(j)), None)
                vague = next((j for j in range(first) if s.id in labels[j].steps and labels[j].unclear
                              and not explained[j]), None)      # `Area ≠ 100`
                if clash is not None:
                    status[s.id], found[s.id] = _REF, (f"{shown[clash]} disagrees with {shown[i]}", 0.0, None)
                elif vague is not None:
                    status[s.id], found[s.id] = _REF, (f"cannot check the line {raw[vague].strip()}", 0.0, None)
                elif unsure is not None:
                    status[s.id], found[s.id] = _REF, (f"cannot check the later line {raw[unsure].strip()}", 0.0, None)
                else:
                    status[s.id], found[s.id] = _EV, (shown[i], conf, lines[i][2])
                continue
            bare = next((i for i in range(len(lines)) if units[i] is None and about(i, s) for v in s.accepted
                         if wanted[v][1] and number(i, v, s.check_method) is _EV), None)
            if bare is not None:
                status[s.id], found[s.id] = _REF, (f"{shown[bare]} has no unit", 0.0, None)
                continue
            nots = [(lines[i][1], shown[i]) for i in range(len(lines)) if lines[i][0] and about(i, s) for v in s.accepted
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
