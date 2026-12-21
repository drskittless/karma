"""Convert the signed app scheme into one frozen MarkRequest."""
from __future__ import annotations

from collections.abc import Mapping

from karma.marking.scheme import Scheme

from .marking import MarkRequest, SchemeStep, StepKind, Subject


def _kind(subject: Subject, check_result: str, check_method: str,
          override: StepKind | None) -> StepKind:
    if override is not None:
        return override
    if check_method == "choice":
        return "mcq"
    if subject == "maths" and check_result:
        return "maths_expr" if check_method else "maths_value"
    if subject in ("theory", "english"):
        return "point"
    raise ValueError("scheme step kind is ambiguous; provide an explicit kind mapping")


def from_scheme(scheme: Scheme, question_id: str, *, set_id: str, subject: Subject, question_text: str,
                answer_image: bytes | None = None, answer_text: str | None = None,
                option_id: str | None = None,
                kind_overrides: Mapping[str, StepKind] | None = None) -> MarkRequest:
    """Build a request from a signed scheme and exactly one option.

    Multi-option questions are marked with ``or_group`` and the service must route them to a teacher.
    ``answer_image`` is the PNG crop already resolved by the workflow from its selected page revision and region.
    """
    scheme.ensure_active_for(set_id)
    question = scheme.question(question_id)
    if not question.options:
        raise ValueError("scheme question has no options")
    if option_id is None:
        if len(question.options) != 1:
            raise ValueError("select one scheme option for the request")
        option = question.options[0]
    else:
        option = question.option(option_id)
    overrides = kind_overrides or {}
    steps = []
    for step in option.steps:
        kind = _kind(subject, step.check_result, step.check_method, overrides.get(step.id))
        accepted = (step.check_result,) if step.check_result else ()
        steps.append(SchemeStep(
            id=step.id,
            description=step.description,
            marks=scheme.marks(step.ticks),
            kind=kind,
            accepted=accepted,
            requires=step.prerequisites,
            carry_forward=step.carry_forward,
            check_method=step.check_method,
        ))
    return MarkRequest(
        question_id=question.id,
        subject=subject,
        question_text=question_text,
        max_marks=scheme.marks(question.max_ticks),
        steps=tuple(steps),
        answer_image=answer_image,
        answer_text=answer_text,
        option_id=option.id,
        or_group=question.id if len(question.options) > 1 else None,
    )
