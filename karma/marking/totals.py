"""M17 Totals: recompute every total from approved step ticks. Never maximise across options silently."""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from karma.domain import QuestionState
from karma.marking.scheme import ChoiceRule, Scheme
from karma.marking.workspace import Decision, Workspace


@dataclass(frozen=True)
class QuestionResult:
    question_id: str
    state: QuestionState
    ticks: int                                 # 0 is a real mark only when state is MARKED
    option_id: str | None = None
    excluded_options: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class BookletResult:
    booklet_id: str
    scheme_version: str
    scheme_fingerprint: str
    tick: Fraction
    questions: dict[str, QuestionResult] = field(default_factory=dict)

    @property
    def total_ticks(self) -> int:
        return sum(r.ticks for r in self.questions.values())

    @property
    def total(self) -> Fraction:
        return self.total_ticks * self.tick

    @property
    def unresolved(self) -> list[str]:
        return [q for q, r in self.questions.items() if r.state in (QuestionState.PENDING, QuestionState.REFERRED)]


def _question(scheme: Scheme, ws: Workspace, qid: str) -> QuestionResult:
    q = scheme.question(qid)
    if qid in ws.referred:
        return QuestionResult(qid, QuestionState.REFERRED, 0, notes=(ws.referred[qid],))
    if qid in getattr(ws, "not_counted", {}):            # D39: extra attempt the teacher ruled out
        return QuestionResult(qid, QuestionState.EXCLUDED_BY_CHOICE, 0, notes=(f"not counted: {ws.not_counted[qid]}",))
    attempted = list(ws.attempted.get(qid, []))
    if not attempted:
        if qid in ws.blank_confirmed:
            return QuestionResult(qid, QuestionState.CONFIRMED_BLANK, 0)
        return QuestionResult(qid, QuestionState.PENDING, 0, notes=("no decision recorded",))

    excluded: tuple[str, ...] = ()
    if len(attempted) > 1:
        if q.choice_rule is ChoiceRule.FIRST_ATTEMPTED:
            excluded = tuple(attempted[1:])
            attempted = attempted[:1]
        elif qid in ws.adjudicated:                    # lead examiner's recorded ruling, not a maximum
            excluded = tuple(o for o in attempted if o != ws.adjudicated[qid])
            attempted = [ws.adjudicated[qid]]
        else:
            return QuestionResult(qid, QuestionState.REFERRED, 0,
                                  notes=(f"options {attempted} all attempted; choice rule requires lead examiner",))
    opt = q.option(attempted[0])

    ticks, notes, pending = 0, [], False
    for s in opt.steps:
        m = ws.marks.get((qid, opt.id, s.id))
        if m is None:
            pending = True; notes.append(f"{s.id}: no decision"); continue
        if m.decision is Decision.HOLD:
            pending = True; notes.append(f"{s.id}: held ({m.reason})"); continue
        blocked = False
        for pr in s.prerequisites:
            pm = ws.marks.get((qid, opt.id, pr))
            if pm is None or pm.decision is Decision.HOLD:
                pending = blocked = True
                notes.append(f"{s.id}: held because prerequisite {pr} is unresolved")
            elif pm.decision is Decision.NO_AWARD and m.decision is Decision.AWARD and not s.carry_forward:
                pending = blocked = True
                notes.append(f"{s.id}: awarded although prerequisite {pr} was not; scheme has no carry-forward")
        if not blocked and m.decision is Decision.AWARD:
            ticks += s.ticks
    if ticks > opt.max_ticks:
        raise AssertionError(f"{qid}: {ticks} ticks exceeds cap {opt.max_ticks}")
    if pending:
        return QuestionResult(qid, QuestionState.PENDING, 0, opt.id, excluded, tuple(notes))
    return QuestionResult(qid, QuestionState.MARKED, ticks, opt.id, excluded, tuple(notes))


def compute(scheme: Scheme, ws: Workspace) -> BookletResult:
    results = {q.id: _question(scheme, ws, q.id) for q in scheme.questions}
    return BookletResult(ws.booklet_id, scheme.version, scheme.fingerprint, scheme.tick, results)
