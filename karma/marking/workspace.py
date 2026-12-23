"""M15 Examiner workspace: step decisions with evidence, revision checks and idempotent replay.

- Every decision cites the page revision(s) it rests on; a rescan of that page invalidates it.
- Writes carry the question revision the examiner saw; a stale revision is a conflict, not an overwrite.
- Each write carries an op_id; replaying after an interruption applies only unacknowledged ops.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from karma.audit import AuditLog
from karma.domain import PageRevision
from karma.marking.scheme import Scheme

AUTO_MARK_ACTOR = "system:auto-mark"


class Decision(str, Enum):
    AWARD = "award"
    NO_AWARD = "no_award"       # an explicit zero for this step
    HOLD = "hold"               # needs inspection (e.g. obscured digit); never treated as zero


EvidenceKey = tuple[str, int, int]   # (booklet_id, page_no, revision)


@dataclass(frozen=True)
class StepMark:
    question_id: str
    option_id: str
    step_id: str
    decision: Decision
    evidence: tuple[EvidenceKey, ...]
    examiner: str
    reason: str = ""


class Conflict(Exception):
    pass


class Workspace:
    def __init__(self, scheme: Scheme, booklet_id: str, set_id: str, audit: AuditLog) -> None:
        scheme.ensure_active_for(set_id)
        self.scheme, self.booklet_id, self._audit = scheme, booklet_id, audit
        self.marks: dict[tuple[str, str, str], StepMark] = {}
        self.attempted: dict[str, list[str]] = {}       # question -> options in order of attempt
        self.blank_confirmed: set[str] = set()
        self.referred: dict[str, str] = {}
        self.adjudicated: dict[str, str] = {}             # question -> option the lead ruled is to be marked
        self.not_counted: dict[str, str] = {}             # question -> teacher's reason (extra 'any k of n' attempt)
        self.invalidated: list[StepMark] = []
        self._rev: dict[str, int] = {}
        self._applied: dict[str, int] = {}               # op_id -> resulting question revision

    # ---- revision and replay helpers ------------------------------------------------------
    def revision(self, qid: str) -> int:
        return self._rev.get(qid, 0)

    def _begin(self, op_id: str, qid: str, expected_revision: int) -> int | None:
        if op_id in self._applied:
            return self._applied[op_id]                  # already acknowledged: no duplicate credit
        if expected_revision != self.revision(qid):
            raise Conflict(f"{qid}: edited elsewhere (now r{self.revision(qid)}, you saw r{expected_revision})")
        return None

    def _commit(self, op_id: str, qid: str, examiner: str, action: str, **data) -> int:
        self._rev[qid] = self.revision(qid) + 1
        self._applied[op_id] = self._rev[qid]
        self._audit.append(examiner, action, booklet_id=self.booklet_id, question_id=qid,
                           scheme_version=self.scheme.version, scheme_fingerprint=self.scheme.fingerprint,
                           question_revision=self._rev[qid], op_id=op_id, **data)
        return self._rev[qid]

    def acknowledged(self, op_id: str) -> bool:
        return op_id in self._applied

    # ---- examiner actions -----------------------------------------------------------------
    def record_attempt(self, op_id: str, qid: str, option_id: str, evidence: tuple[EvidenceKey, ...],
                       examiner: str, expected_revision: int) -> int:
        if (done := self._begin(op_id, qid, expected_revision)) is not None:
            return done
        self.scheme.question(qid).option(option_id)
        order = self.attempted.setdefault(qid, [])
        if option_id not in order:
            order.append(option_id)
        return self._commit(op_id, qid, examiner, "attempt_linked", option_id=option_id, evidence=list(evidence))

    def record(self, op_id: str, qid: str, option_id: str, step_id: str, decision: Decision,
               evidence: tuple[EvidenceKey, ...], examiner: str, expected_revision: int, reason: str = "") -> int:
        if (done := self._begin(op_id, qid, expected_revision)) is not None:
            return done
        self.scheme.question(qid).option(option_id).step(step_id)       # validates IDs
        if not evidence:
            raise ValueError("a step decision must cite the page revision it rests on")
        if decision is Decision.HOLD and not reason:
            raise ValueError("a hold needs a reason")
        prior = self.marks.get((qid, option_id, step_id))
        self.marks[(qid, option_id, step_id)] = StepMark(qid, option_id, step_id, decision, tuple(evidence), examiner, reason)
        order = self.attempted.setdefault(qid, [])
        if option_id not in order:
            order.append(option_id)
        return self._commit(op_id, qid, examiner, "step_decided", option_id=option_id, step_id=step_id,
                            decision=decision.value, evidence=list(evidence), reason=reason,
                            previous=prior.decision.value if prior else None)

    def confirm_blank(self, op_id: str, qid: str, examiner: str, expected_revision: int) -> int:
        if (done := self._begin(op_id, qid, expected_revision)) is not None:
            return done
        self.blank_confirmed.add(qid)
        return self._commit(op_id, qid, examiner, "question_confirmed_blank")

    def refer(self, op_id: str, qid: str, reason: str, examiner: str, expected_revision: int) -> int:
        if (done := self._begin(op_id, qid, expected_revision)) is not None:
            return done
        self.referred[qid] = reason
        return self._commit(op_id, qid, examiner, "question_referred", reason=reason)

    def resolve_referral(self, op_id: str, qid: str, lead: str, expected_revision: int, note: str) -> int:
        if (done := self._begin(op_id, qid, expected_revision)) is not None:
            return done
        self.referred.pop(qid, None)
        return self._commit(op_id, qid, lead, "referral_resolved", note=note)

    def set_not_counted(self, op_id: str, qid: str, reason: str, examiner: str, expected_revision: int,
                        counted: bool = False) -> int:
        """D39: the teacher rules that an attempted part of an 'any k of n' question does not count (extra
        attempt), with a reason; `counted=True` undoes it. Never chosen automatically."""
        if (done := self._begin(op_id, qid, expected_revision)) is not None:
            return done
        self.scheme.question(qid)
        if counted:
            self.not_counted.pop(qid, None)
            return self._commit(op_id, qid, examiner, "question_counted_again")
        if len(reason.strip()) < 3:
            raise ValueError("a part that does not count needs a reason")
        self.not_counted[qid] = reason.strip()
        return self._commit(op_id, qid, examiner, "question_not_counted", reason=reason.strip())

    def adjudicate_option(self, op_id: str, qid: str, option_id: str, lead: str, expected_revision: int,
                          note: str) -> int:
        """Lead examiner rules which attempted OR option is marked, citing the authority's instruction.
        Never chosen automatically and never by comparing scores (the refer-if-both rule stays in force)."""
        if (done := self._begin(op_id, qid, expected_revision)) is not None:
            return done
        if not note:
            raise ValueError("an OR ruling needs a note citing the instruction applied")
        self.scheme.question(qid).option(option_id)
        if option_id not in self.attempted.get(qid, []):
            raise ValueError(f"{qid}: option {option_id} was not attempted")
        self.adjudicated[qid] = option_id
        return self._commit(op_id, qid, lead, "or_option_adjudicated", option_id=option_id, note=note)

    # ---- capture hook ---------------------------------------------------------------------
    def invalidate_auto_marks(self, op_id: str, qid: str, reason: str, expected_revision: int) -> int:
        if (done := self._begin(op_id, qid, expected_revision)) is not None:
            return done
        keys = [key for key, mark in self.marks.items() if key[0] == qid and mark.examiner == AUTO_MARK_ACTOR]
        self.invalidated.extend(self.marks.pop(key) for key in keys)
        self.referred.setdefault(qid, reason)
        return self._commit(op_id, qid, AUTO_MARK_ACTOR, "auto_marks_invalidated", reason=reason,
                            steps=[key[2] for key in keys])

    def invalidate_page(self, old: PageRevision, new: PageRevision) -> list[StepMark]:
        """Listener for BookletCapture.on_supersede: drop decisions resting on the replaced image."""
        hit = [k for k, m in self.marks.items() if old.key in m.evidence]
        dropped = []
        for k in hit:
            m = self.marks.pop(k)
            dropped.append(m)
            self.invalidated.append(m)
            self._rev[m.question_id] = self.revision(m.question_id) + 1
            self._audit.append("system", "decision_invalidated", booklet_id=self.booklet_id,
                               question_id=m.question_id, option_id=m.option_id, step_id=m.step_id,
                               old_page_revision=list(old.key), new_page_revision=list(new.key))
        return dropped
