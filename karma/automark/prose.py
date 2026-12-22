"""ProseMarker: awards scheme points on theory and English answers from a local LLM, only on verified quotes.

The model decides per point (met, not_met, unclear) and quotes the answer. A point counts only when the quote is found
verbatim in the answer; the model can only lower automation. Marks come from the scheme, never from the model."""
from __future__ import annotations

import itertools
import logging
import math
import re
import statistics
import time
from fractions import Fraction

from karma.contracts.marking import MarkRequest, MarkResult, SchemeStep, StepAward

from .confidence import DEFAULT_THRESHOLD, clamp01, line_confidence, question_confidence
from .prompt import (MAX_ANSWER_CHARS, MAX_QUOTE_CHARS, PROMPT_VERSION, PromptError, addressed_to_marker, build_prompt,
                     decision_schema, has_control_tokens, label_map, prompt_fits, sanitise)
from .protocols import AnswerReader, LLMClient
from .spans import keyword_overlap, normalise, scheme_word_share, verify_quote

log = logging.getLogger(__name__)
MODEL = "karma-prose-marker"
MODEL_VERSION = f"prose-marker-1/{PROMPT_VERSION}"
MIN_WORDS = 3
MAX_EMPTY_LINES = 0.20
MIN_MEDIAN_LINE_CONFIDENCE = 0.5
_VERDICTS = ("met", "not_met", "unclear")
_WORDS = re.compile(r"\w+")
# Surface qualities a content-only marker cannot judge; fail closed on any mention (substring, case-insensitive).
_ENGLISH_SURFACE = re.compile(r"express|format|grammar|spell|fluen|handwrit|presentation|vocabular|punctuat|coheren|relevan|"
                              r"accura|style|tone|organi[sz]|word limit|creativ|layout|sentence|tense|structure|original|"
                              r"appropriate", re.I)
_NEGATION = re.compile(r"\b(?:not|no|never|neither|nor|cannot|without|false|untrue|incorrect|wrong|myth|misconception|"
                       r"but|however)\b|n't\b")
MIN_STEP_OVERLAP = 0.5          # share of a step's keywords a verified quote must contain
STUFFED_SHARE, STUFFED_OTHER = 0.8, 5


def _clip(text: str) -> str:
    return text if len(text) <= 200 else text[:199] + "…"


def _unit(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v <= 1


def _sentence(text: str, start: int, end: int) -> str:
    left = max((text.rfind(c, 0, start) for c in ".!?\n"), default=-1) + 1
    right = min((i for i in (text.find(c, end) for c in ".!?\n") if i >= 0), default=len(text))
    return text[left:right]


def _contradicted(step: SchemeStep, sentence: str) -> bool:
    """A negation or contrast word in the quoted sentence that the scheme point itself does not use."""
    own = set(re.findall(r"[\w']+", normalise(" ".join((step.description, *step.accepted)))[0]))
    return any(m.group() not in own for m in _NEGATION.finditer(normalise(sentence)[0]))


def _box(box):
    ok = (isinstance(box, tuple) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)
          and 0 <= box[0] <= box[2] <= 1 and 0 <= box[1] <= box[3] <= 1)
    return tuple(float(v) for v in box) if ok else None


class ProseMarker:
    """Marks theory and English answers point by point; the model can only lower automation.

    allow_partial is off by default: a missed point made in other words has keyword overlap 0, so its not_met
    confidence would be 1.0 and no threshold could stop the deduction. With it off, any missed point sends the
    whole answer to the teacher. Turn it on only after the thresholds are calibrated.
    """

    def __init__(self, reader: AnswerReader | None = None, llm: LLMClient | None = None, *, subject: str,
                 threshold: float = DEFAULT_THRESHOLD, text_confidence: float = 1.0, allow_partial: bool = False,
                 max_steps: int = 12, ctx_size: int = 4096) -> None:
        if not 0.0 <= threshold <= 1.0 or not 0.0 <= text_confidence <= 1.0:
            raise ValueError("threshold and text_confidence must be between 0 and 1")
        if subject not in ("theory", "english"):
            raise ValueError("subject must be theory or english")
        self.reader, self.llm, self.subject, self.threshold = reader, llm, subject, threshold
        self.text_confidence, self.allow_partial, self.max_steps, self.ctx_size = text_confidence, allow_partial, max_steps, ctx_size

    def _teacher(self, req: MarkRequest, reason: str, model: str = MODEL, evidence=None, conf: float = 0.0,
                 timings=None) -> MarkResult:
        awards = tuple(StepAward(s.id, Fraction(0), *(evidence or {}).get(s.id, (_clip(f"refer: {reason}"), 0.0, None)))
                       for s in req.steps)
        return MarkResult(req.question_id, "teacher", None, req.max_marks, clamp01(conf), awards, reason, model,
                          MODEL_VERSION, self.threshold, timings or {"read": 0, "model": 0, "total": 0})

    def _precheck(self, req: MarkRequest) -> str:
        if req.or_group is not None:
            return "OR group: the teacher chooses the alternative"
        if req.subject != self.subject:
            return f"not a {self.subject} question"
        if not isinstance(req.question_text, str) or not isinstance(req.max_marks, Fraction) or req.max_marks <= 0:
            return "question text or maximum marks invalid"
        if not req.steps or len({s.id for s in req.steps}) != len(req.steps):
            return "scheme steps missing or duplicated"
        if any(type(s.marks) is not Fraction or s.marks <= 0 for s in req.steps):
            return "step marks must be positive fractions"
        if sum((s.marks for s in req.steps), Fraction(0)) != req.max_marks:
            return "step marks do not sum to the question maximum"
        if len(req.steps) > self.max_steps:
            return "too many scheme steps for one prompt"
        for s in req.steps:
            if s.kind != "point":
                return f"step {s.id} is not a point step"
            if not isinstance(s.description, str) or not s.description.strip() or not all(isinstance(a, str) for a in s.accepted):
                return f"step {s.id} has no description"
            if self.subject == "english" and _ENGLISH_SURFACE.search(" ".join((s.description, *s.accepted))):
                return f"step {s.id} judges expression, which this marker cannot do"
        return ""

    def _lines(self, req: MarkRequest):
        """Raw (text, confidence, box) per line, the source name and a refusal reason."""
        if req.answer_text is not None and not isinstance(req.answer_text, str):
            return [], "", "answer text invalid"
        if req.answer_text is not None and req.answer_text.strip():
            return [(t, self.text_confidence, None) for t in req.answer_text.splitlines()], "text", ""
        if not req.answer_image:
            return [], "", "no answer supplied"
        if self.reader is None:
            return [], "", "no reader configured"
        try:
            readings = list(self.reader.read(req.answer_image))
        except Exception:
            return [], "", "reader unavailable"
        try:
            if not all(isinstance(r.text, str) and _unit(r.confidence) and (r.min_conf is None or _unit(r.min_conf))
                       for r in readings):
                raise ValueError
            lines = [(r.text, line_confidence(r.confidence, r.min_conf), _box(r.box)) for r in readings]
        except Exception:
            return [], "", "reader output invalid"
        return lines, getattr(self.reader, "name", "reader"), ""

    def mark(self, req: MarkRequest) -> MarkResult:
        t0 = time.perf_counter()
        reason = self._precheck(req)
        if reason:
            return self._teacher(req, reason)
        raw, source, reason = self._lines(req)
        t1 = time.perf_counter()
        model = f"{MODEL}+{getattr(self.llm, 'name', 'no-llm')}+{source or 'none'}"
        ms = lambda a, b: int((b - a) * 1000)
        timings = {"read": ms(t0, t1), "model": 0, "total": ms(t0, t1)}
        reason = reason or self._readable(raw, source == "text")
        if reason:
            return self._teacher(req, reason, model, timings=timings)
        if any(has_control_tokens(t) for t, _, _ in raw):
            return self._teacher(req, "answer contains control tokens", model, timings=timings)
        lines = [(sanitise(t, max_chars=20 * len(t) + 20), c, b) for t, c, b in raw]       # NFKC can lengthen text
        sent = "\n".join(t for t, _, _ in lines)
        if len(sent) > MAX_ANSWER_CHARS:
            return self._teacher(req, "answer is too long to mark", model, timings=timings)
        if sanitise(sent, max_chars=len(sent)) != sent:
            return self._teacher(req, "answer changed by sanitising", model, timings=timings)
        if len(_WORDS.findall(sent)) < MIN_WORDS:
            return self._teacher(req, "too little text to mark", model, timings=timings)
        if addressed_to_marker(sent):
            return self._teacher(req, "answer contains text addressed to the marker", model, timings=timings)
        hits, others = scheme_word_share(req.steps, sent)
        if others < STUFFED_OTHER and hits >= STUFFED_SHARE * (hits + others):
            return self._teacher(req, "answer repeats the scheme wording only", model, timings=timings)
        if self.llm is None:
            return self._teacher(req, "no model configured", model, timings=timings)
        try:
            prompt = build_prompt(req.question_text, req.steps, sent, self.subject)
        except PromptError as exc:
            return self._teacher(req, f"prompt refused: {exc}", model, timings=timings)
        max_tokens = 80 * len(req.steps) + 64
        if not prompt_fits(prompt, self.ctx_size, max_tokens):
            return self._teacher(req, "prompt does not fit the model context", model, timings=timings)
        try:
            out = self.llm.complete_json(prompt, decision_schema(req.steps), max_tokens=max_tokens)
        except Exception as exc:
            log.debug("model call failed: %s", type(exc).__name__)
            return self._teacher(req, "model unavailable", model, timings=timings)
        t2 = time.perf_counter()
        timings = {"read": ms(t0, t1), "model": ms(t1, t2), "total": ms(t0, t2)}
        try:
            verdicts = self._decisions(out, req.steps)
            if verdicts is not None:
                return self._route(req, verdicts, sent, lines, model, timings)
        except Exception as exc:
            log.debug("decision handling failed: %s", type(exc).__name__)
        return self._teacher(req, "model output invalid", model, timings=timings)

    @staticmethod
    def _readable(raw, is_text: bool) -> str:
        total = sum(len(t) + 1 for t, _, _ in raw)
        if total > MAX_ANSWER_CHARS + 1:
            return "answer is too long to mark"
        if not any(t.strip() for t, _, _ in raw):
            return "no answer supplied"
        if not is_text and (sum(1 for t, _, _ in raw if not t.strip()) > MAX_EMPTY_LINES * len(raw)
                            or statistics.median(c for _, c, _ in raw) < MIN_MEDIAN_LINE_CONFIDENCE):
            return "answer not readable with enough confidence"
        return ""

    @staticmethod
    def _decisions(out, steps: tuple[SchemeStep, ...]):
        """{step id: (verdict, quote)} or None unless the reply has exactly one valid decision per label. Checked here
        because the client's validator ignores maxItems and maxLength."""
        labels = label_map(steps)
        items = out.get("decisions") if isinstance(out, dict) else None
        if not isinstance(items, list) or len(items) != len(steps):
            return None
        found = {}
        for item in items:
            if not isinstance(item, dict):
                return None
            label, verdict, quote = item.get("step_id"), item.get("verdict"), item.get("quote")
            if not (isinstance(label, str) and label in labels and label not in found and isinstance(verdict, str)
                    and verdict in _VERDICTS and isinstance(quote, str) and len(quote) <= MAX_QUOTE_CHARS):
                return None
            found[label] = (verdict, quote)
        return {labels[label]: decision for label, decision in found.items()}

    def _route(self, req: MarkRequest, verdicts, sent: str, lines, model: str, timings) -> MarkResult:
        spans, at = [], 0
        for text, conf, box in lines:
            spans.append((at, at + len(text), conf, box))
            at += len(text) + 1
        answer_conf = min((c for (a, b, c, _), (t, _, _) in zip(spans, lines) if t.strip()), default=0.0)
        reasons, status, found, matched = [], {}, {}, {}
        for step in req.steps:
            verdict, quote = verdicts[step.id]
            if verdict == "unclear":
                reasons.append(f"step {step.id}: the model is unsure")
                status[step.id], found[step.id] = "refer", ("refer: the model is unsure", 0.0, None)
            elif verdict == "not_met":
                if quote.strip():
                    reasons.append(f"step {step.id}: not met but quoted text")
                    status[step.id], found[step.id] = "refer", ("refer: inconsistent decision", 0.0, None)
                else:       # rubric words in the answer while the model says not met: less sure
                    status[step.id] = "not_met"
                    found[step.id] = ("not met", answer_conf * (1 - keyword_overlap(step, sent)), None)
            else:
                m = verify_quote(quote, sent, req.question_text)
                text = sent[m.start:m.end] if m else ""
                overlap = keyword_overlap(step, text) if m else 0.0
                if m is None or m.score < 1.0 or overlap < MIN_STEP_OVERLAP:
                    reasons.append(f"step {step.id}: quote not verified")
                    status[step.id], found[step.id] = "refer", ("refer: quote not verified", 0.0, None)
                    continue
                if _contradicted(step, _sentence(sent, m.start, m.end)):
                    reasons.append(f"step {step.id}: the sentence may deny or contrast the point")
                    status[step.id], found[step.id] = "refer", ("refer: negation near the quote", 0.0, None)
                    continue
                matched[step.id] = (m.start, m.end)
                hit = [s for s in spans if s[0] < m.end and s[1] > m.start]
                boxes = [s[3] for s in hit]
                box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                       max(b[3] for b in boxes)) if boxes and all(boxes) else None
                conf = min((s[2] for s in hit), default=answer_conf) * (0.5 + 0.5 * overlap)
                status[step.id], found[step.id] = "met", (f"met: {quote}", conf, box)
        for a, b in itertools.combinations(matched, 2):     # one stretch of text cannot earn two points
            if matched[a][0] < matched[b][1] and matched[b][0] < matched[a][1]:
                reasons.append(f"steps {a} and {b} rest on the same words")
                for sid in (a, b):
                    status[sid], found[sid] = "refer", ("refer: shared evidence", 0.0, None)
        changed = True
        while changed:                      # a required point must be met unless the scheme carries forward; repeat
            changed = False                 # until stable so chains give the same result in any step order
            for step in req.steps:
                missing = [r for r in step.requires if status.get(r) != "met"]
                if status[step.id] == "met" and missing and not step.carry_forward:
                    status[step.id], changed = "not_met", True
                    found[step.id] = (f"not met: requires {', '.join(missing)}", found[step.id][1], None)
        conf = question_confidence(found[s.id][1] for s in req.steps)
        evidence = {sid: (_clip(e), clamp01(c), b) for sid, (e, c, b) in found.items()}
        missed = [s for s in req.steps if status[s.id] == "not_met"]
        if not reasons and not any(status[s.id] == "met" for s in req.steps):
            reasons.append("no scheme point evidenced")
        if not reasons and missed and not self.allow_partial:
            reasons.append("a scheme point is not met and partial marks are off")
        if reasons:
            return self._teacher(req, reasons[0] + ": the teacher marks", model, evidence, conf, timings)
        awards = tuple(StepAward(s.id, s.marks if status[s.id] == "met" else Fraction(0), *evidence[s.id])
                       for s in req.steps)
        marks = sum((a.awarded for a in awards), Fraction(0))
        if conf >= self.threshold:          # the threshold is the last comparison; nothing else depends on it
            return MarkResult(req.question_id, "auto", marks, req.max_marks, clamp01(conf), awards,
                              "every scheme point decided with verified quotes above the threshold", model,
                              MODEL_VERSION, self.threshold, timings)
        return self._teacher(req, "confidence below threshold: the teacher marks", model, evidence, conf, timings)


class TheoryMarker(ProseMarker):
    def __init__(self, reader: AnswerReader | None = None, llm: LLMClient | None = None, **kw) -> None:
        super().__init__(reader, llm, subject="theory", **kw)


class EnglishMarker(ProseMarker):
    def __init__(self, reader: AnswerReader | None = None, llm: LLMClient | None = None, **kw) -> None:
        super().__init__(reader, llm, subject="english", **kw)
