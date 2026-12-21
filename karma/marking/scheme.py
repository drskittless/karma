"""M11 Schemes: versioned, second-reviewed, signed marking schemes. Marks are integer ticks."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from fractions import Fraction


@dataclass(frozen=True)
class Step:
    id: str
    ticks: int                              # credit in units of Scheme.tick
    description: str
    prerequisites: tuple[str, ...] = ()     # step IDs that must be awarded first
    carry_forward: bool = False             # may be awarded on an incorrect prerequisite (error carried forward)
    check_result: str = ""                  # M12: value the step must reach (empty = no automatic check)
    check_method: str = ""                  # M12: authorised working whose numbers must appear (empty = value only)


@dataclass(frozen=True)
class Option:
    id: str
    steps: tuple[Step, ...]

    @property
    def max_ticks(self) -> int:
        return sum(s.ticks for s in self.steps)

    def step(self, step_id: str) -> Step:
        for s in self.steps:
            if s.id == step_id:
                return s
        raise KeyError(step_id)


class ChoiceRule(str, Enum):
    SINGLE = "single"                    # only one option exists
    REFER_IF_MULTIPLE = "refer"          # more than one option attempted -> lead examiner
    FIRST_ATTEMPTED = "first_attempted"  # approved rule: mark the option attempted first, exclude others


@dataclass(frozen=True)
class Question:
    id: str
    options: tuple[Option, ...]
    choice_rule: ChoiceRule = ChoiceRule.SINGLE

    def __post_init__(self) -> None:
        if len(self.options) > 1 and self.choice_rule is ChoiceRule.SINGLE:
            raise SchemeError(f"{self.id}: several options need an explicit choice rule")
        if len({o.max_ticks for o in self.options}) > 1:
            raise SchemeError(f"{self.id}: options must carry the same maximum")
        for o in self.options:
            ids = {s.id for s in o.steps}
            for s in o.steps:
                if s.ticks < 0 or not set(s.prerequisites) <= ids:
                    raise SchemeError(f"{self.id}/{o.id}/{s.id}: bad ticks or unknown prerequisite")

    @property
    def max_ticks(self) -> int:
        return self.options[0].max_ticks

    def option(self, option_id: str) -> Option:
        for o in self.options:
            if o.id == option_id:
                return o
        raise KeyError(option_id)


class SchemeError(Exception):
    pass


class Status(str, Enum):
    DRAFT = "draft"
    REVIEWED = "reviewed"
    SIGNED = "signed"


@dataclass
class Scheme:
    set_id: str
    version: str
    tick: Fraction                          # smallest approved increment, e.g. 1/2 mark
    questions: tuple[Question, ...]
    author: str
    source: str = ""
    status: Status = Status.DRAFT
    reviewer: str | None = None
    signer: str | None = None
    _fingerprint: str | None = field(default=None, repr=False)

    def question(self, qid: str) -> Question:
        for q in self.questions:
            if q.id == qid:
                return q
        raise KeyError(qid)

    @property
    def fingerprint(self) -> str:
        body = json.dumps({"set": self.set_id, "version": self.version, "tick": str(self.tick),
                           "questions": [asdict(q) for q in self.questions]}, sort_keys=True, default=str)
        return hashlib.sha256(body.encode()).hexdigest()

    def review(self, reviewer: str) -> None:
        if self.status is not Status.DRAFT:
            raise SchemeError("only a draft can be reviewed")
        if reviewer == self.author:
            raise SchemeError("reviewer must be independent of the author")
        self.reviewer, self.status = reviewer, Status.REVIEWED
        self._fingerprint = self.fingerprint

    def sign(self, signer: str) -> None:
        if self.status is not Status.REVIEWED:
            raise SchemeError("scheme must be independently reviewed before signing")
        if self.fingerprint != self._fingerprint:
            raise SchemeError("scheme changed after review")
        self.signer, self.status = signer, Status.SIGNED

    def activate(self, admin: str, problems: list[str] | tuple[str, ...] = ()) -> None:
        """Single authorised activation by the Admin (D27): allowed only from draft and only when the validation
        checks reported no problems. Records the admin as reviewer and signer; the fingerprint locks the content."""
        if self.status is not Status.DRAFT:
            raise SchemeError("only a draft can be activated")
        if problems:
            raise SchemeError("scheme fails validation: " + "; ".join(problems[:10]))
        if not self.questions:
            raise SchemeError("scheme has no questions")
        self.reviewer = self.signer = admin
        self.status = Status.SIGNED
        self._fingerprint = self.fingerprint

    def ensure_active_for(self, set_id: str) -> None:
        if self.status is not Status.SIGNED:
            raise SchemeError(f"scheme {self.version} is {self.status.value}, not signed")
        if self.fingerprint != self._fingerprint:
            raise SchemeError("scheme changed after signing")
        if set_id != self.set_id:
            raise SchemeError(f"scheme is for set {self.set_id}, booklet is set {set_id}")

    def marks(self, ticks: int) -> Fraction:
        return ticks * self.tick
