"""Frozen Phase 2 marking contract. Values are exact; ambiguous work routes to a teacher."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, Mapping, Protocol

Subject = Literal["maths", "theory", "english"]
StepKind = Literal["maths_value", "maths_expr", "point", "mcq", "exact"]
Route = Literal["auto", "teacher"]


@dataclass(frozen=True)
class SchemeStep:
    id: str
    description: str
    marks: Fraction
    kind: StepKind
    accepted: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()
    carry_forward: bool = False
    check_method: str = ""


@dataclass(frozen=True)
class MarkRequest:
    question_id: str
    subject: Subject
    question_text: str
    max_marks: Fraction
    steps: tuple[SchemeStep, ...]
    answer_image: bytes | None = None
    answer_text: str | None = None
    option_id: str | None = None
    or_group: str | None = None


@dataclass(frozen=True)
class StepAward:
    step_id: str
    awarded: Fraction
    evidence: str
    confidence: float
    box: tuple[float, float, float, float] | None = None


@dataclass(frozen=True)
class MarkResult:
    question_id: str
    route: Route
    marks: Fraction | None
    max_marks: Fraction
    confidence: float
    steps: tuple[StepAward, ...]
    reason: str
    model: str
    model_version: str
    threshold: float
    timings_ms: Mapping[str, int]


class MarkingService(Protocol):
    def mark(self, req: MarkRequest) -> MarkResult: ...


def validate_result(req: MarkRequest, result: MarkResult) -> None:
    """Raise ValueError if a service result violates the frozen structural contract."""
    # Marks are exact: floats compare equal to Fractions (Fraction(3, 2) == 1.5), so check types explicitly.
    if not isinstance(result.max_marks, Fraction) or (result.marks is not None and not isinstance(result.marks, Fraction)):
        raise ValueError("marks and max_marks must be Fraction")
    if any(not isinstance(award.awarded, Fraction) for award in result.steps):
        raise ValueError("step awards must be Fraction")
    if result.question_id != req.question_id or result.max_marks != req.max_marks:
        raise ValueError("result question or maximum does not match request")
    if not 0.0 <= result.confidence <= 1.0 or not 0.0 <= result.threshold <= 1.0:
        raise ValueError("confidence and threshold must be probabilities")
    if result.marks is None:
        if result.route != "teacher":
            raise ValueError("an ambiguous result with no marks must route to teacher")
        if any(award.awarded != 0 for award in result.steps):
            raise ValueError("an ambiguous result cannot award marks")
    elif not Fraction(0) <= result.marks <= req.max_marks:
        raise ValueError("marks fall outside the request maximum")
    if result.route == "auto" and result.confidence < result.threshold:
        raise ValueError("automatic route is below its threshold")
    step_by_id = {step.id: step for step in req.steps}
    if len(step_by_id) != len(req.steps):
        raise ValueError("request step ids must be unique")
    if len({award.step_id for award in result.steps}) != len(result.steps):
        raise ValueError("result step awards must be unique")
    total = Fraction(0)
    for award in result.steps:
        step = step_by_id.get(award.step_id)
        if step is None or not Fraction(0) <= award.awarded <= step.marks:
            raise ValueError("award references an unknown step or exceeds its marks")
        if not 0.0 <= award.confidence <= 1.0:
            raise ValueError("step confidence must be a probability")
        if award.box is not None and (len(award.box) != 4 or not (0 <= award.box[0] <= award.box[2] <= 1)
                                      or not (0 <= award.box[1] <= award.box[3] <= 1)):
            raise ValueError("evidence box must be normalized x0,y0,x1,y1")
        total += award.awarded
    if result.marks is not None and result.marks != total:
        raise ValueError("total marks must equal the step awards")
    if req.or_group is not None and result.route != "teacher":
        raise ValueError("OR groups must route to teacher")
