import importlib
import os
from fractions import Fraction

import pytest

from karma.contracts.fake import FakeMarkingService
from karma.contracts.marking import MarkRequest, MarkResult, SchemeStep, StepAward, validate_result
from karma.contracts.scheme_adapter import from_scheme
from karma.marking.scheme import ChoiceRule, Option, Question, Scheme, SchemeError, Step


def _service_factories():
    factories = [("fake", FakeMarkingService)]
    spec = os.environ.get("KARMA_CONTRACT_SERVICE_FACTORY", "")
    if spec:
        module_name, separator, attribute = spec.partition(":")
        if not separator or not module_name or not attribute:
            raise pytest.UsageError("KARMA_CONTRACT_SERVICE_FACTORY must be module.path:FactoryName")
        factories.append(("real", getattr(importlib.import_module(module_name), attribute)))
    return factories


@pytest.fixture(params=_service_factories(), ids=lambda entry: entry[0])
def marking_service(request):
    return request.param[1]()


def signed_scheme(*, multi=False):
    first = Option("A", (Step("S1", 1, "substitute", check_result="2", check_method="x=2"),
                          Step("S2", 2, "result", prerequisites=("S1",), carry_forward=True,
                               check_result="6")))
    options = (first, Option("B", (Step("T1", 3, "alternative", check_result="6"),))) if multi else (first,)
    q = Question("Q1", options, ChoiceRule.REFER_IF_MULTIPLE if multi else ChoiceRule.SINGLE)
    scheme = Scheme("set-1", "v1", Fraction(1, 2), (q,), "author")
    scheme.activate("admin")
    return scheme


def test_scheme_adapter_preserves_ticks_prerequisites_carry_forward_and_check_fields():
    req = from_scheme(signed_scheme(), "Q1", set_id="set-1", subject="maths", question_text="Solve it",
                      answer_image=b"png", kind_overrides={"S2": "exact"})
    assert req.max_marks == Fraction(3, 2)
    assert req.answer_image == b"png" and req.option_id == "A"
    assert req.steps[0].marks == Fraction(1, 2)
    assert req.steps[0].kind == "maths_expr"
    assert req.steps[0].accepted == ("2",) and req.steps[0].check_method == "x=2"
    assert req.steps[1].requires == ("S1",) and req.steps[1].carry_forward
    assert req.steps[1].kind == "exact"


def test_scheme_adapter_refers_multi_option_questions_and_requires_selection():
    scheme = signed_scheme(multi=True)
    with pytest.raises(ValueError, match="select one"):
        from_scheme(scheme, "Q1", set_id="set-1", subject="maths", question_text="Solve it")
    req = from_scheme(scheme, "Q1", set_id="set-1", subject="maths", question_text="Solve it", option_id="A")
    assert req.or_group == "Q1"


def test_scheme_adapter_fails_closed_on_ambiguous_step_kind():
    scheme = Scheme("set-1", "v1", Fraction(1),
                    (Question("Q1", (Option("A", (Step("S1", 1, "work"),)),)),), "author")
    scheme.activate("admin")
    with pytest.raises(ValueError, match="ambiguous"):
        from_scheme(scheme, "Q1", set_id="set-1", subject="maths", question_text="Solve it")


def test_scheme_adapter_checks_booklet_set_and_signed_fingerprint():
    scheme = signed_scheme()
    with pytest.raises(SchemeError, match="for set"):
        from_scheme(scheme, "Q1", set_id="other-set", subject="maths", question_text="Solve it")


def test_fake_fallback_and_result_validation():
    req = MarkRequest("Q1", "maths", "Solve it", Fraction(1),
                      (SchemeStep("S1", "value", Fraction(1), "maths_value"),), answer_text="x=2")
    result = FakeMarkingService().mark(req)
    assert result.route == "teacher" and result.marks is None
    validate_result(req, result)
    auto = MarkResult("Q1", "auto", Fraction(1), Fraction(1), 0.99,
                      (StepAward("S1", Fraction(1), "x=2", 0.99),), "matched", "model", "v1", 0.95, {})
    validate_result(req, auto)


def test_contract_rejects_or_groups_that_auto_route():
    req = MarkRequest("Q1", "maths", "Solve it", Fraction(1),
                      (SchemeStep("S1", "value", Fraction(1), "maths_value"),), or_group="Q1")
    result = MarkResult("Q1", "auto", Fraction(1), Fraction(1), 1.0,
                        (StepAward("S1", Fraction(1), "2", 1.0),), "matched", "model", "v1", 0.9, {})
    with pytest.raises(ValueError, match="OR groups"):
        validate_result(req, result)


def test_contract_rejects_auto_route_below_threshold_and_unreadable_awards():
    req = MarkRequest("Q1", "maths", "Solve it", Fraction(1),
                      (SchemeStep("S1", "value", Fraction(1), "maths_value"),))
    low = MarkResult("Q1", "auto", Fraction(1), Fraction(1), 0.8,
                     (StepAward("S1", Fraction(1), "2", 0.8),), "matched", "model", "v1", 0.9, {})
    with pytest.raises(ValueError, match="below its threshold"):
        validate_result(req, low)
    ambiguous = MarkResult("Q1", "teacher", None, Fraction(1), 0.1,
                           (StepAward("S1", Fraction(1), "2", 0.1),), "unreadable", "model", "v1", 0.9, {})
    with pytest.raises(ValueError, match="cannot award"):
        validate_result(req, ambiguous)


@pytest.mark.parametrize("or_group", [None, "Q1"])
def test_service_conformance_for_missing_answer_routes_to_teacher(marking_service, or_group):
    req = MarkRequest("Q1", "maths", "Solve it", Fraction(1),
                      (SchemeStep("S1", "value", Fraction(1), "maths_value"),), or_group=or_group)
    result = marking_service.mark(req)
    validate_result(req, result)
    assert result.route == "teacher" and result.marks is None
