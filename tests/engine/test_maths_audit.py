"""A-1 (#6) maths parser audit findings: number juxtaposition, bounded expansion, three-valued comparison,
unusable scheme values."""
import time

import pytest

from karma.scoring import maths
from karma.scoring.maths import Status, verify_step


def test_two_numbers_side_by_side_are_not_multiplied():
    assert verify_step("3 5", "15").status is Status.REFER
    with pytest.raises(maths.Unsupported):
        maths.parse("3 5")


@pytest.mark.parametrize("line", ["3 5", "2.5 3", "2 3x", "x 2 3", "2^3 4", "3 5 = 15"])
def test_number_followed_by_number_is_unsupported(line):
    with pytest.raises(maths.Unsupported):
        maths.parse_chain(line)


@pytest.mark.parametrize("line, value", [
    ("3(5)", 15), ("3*5", 15), ("59(2)", 118), ("(2)(3)", 6), ("(2)3", 6), ("3 (5)", 15), ("sqrt(4)5", 10),
])
def test_bracketed_and_explicit_products_still_parse(line, value):
    assert maths.parse(line).value == value


@pytest.mark.parametrize("line", ["2x", "x y", "x 3", "2 x", "3 sqrt(4)"])
def test_symbol_and_sqrt_implicit_multiplication_still_parses(line):
    maths.parse(line)


@pytest.mark.parametrize("line, result", [
    ("(a+b+c+d+e+f+g)^12", "1"),
    ("(a+b+c)^10*(d+e+f)^10", "1"),
    ("(a+b+c+d+e)^12*(f+g+h+i+j)^12", "1"),
    ("(a+b+c+d+e+f+g)^12 = (a+b+c+d+e+f+g)^12", "1"),
])
def test_huge_symbolic_expansion_is_referred_quickly(line, result):
    t = time.perf_counter()
    assert verify_step(line, result).status is Status.REFER
    assert time.perf_counter() - t < 2


def test_equal_is_false_for_oversized_expressions():
    a = maths.parse("(a+b+c+d+e+f+g)^12").value
    b = maths.parse("(a+b+c+d+e+f+g)^11*(a+b+c+d+e+f+h)").value
    assert maths.equal(a, b) is False
    assert maths._compare(a, b) == maths.UNDECIDED


def test_cancellable_fraction_is_evidenced():
    assert verify_step("(x^2-1)/(x-1)=x+1", "x+1").status is Status.EVIDENCED
    assert verify_step("(x^2-1)/(x-1)", "x+1").status is Status.EVIDENCED


@pytest.mark.parametrize("line, result", [("(x+1)^2=x^2+1", "x^2+1"), ("(x^2-1)/(x-1)=x-1", "x-1"), ("x^2-1=(x-1)(x-1)", "x^2-2x+1")])
def test_wrong_symbolic_transition_stays_not_evidenced(line, result):
    assert verify_step(line, result).status is Status.NOT_EVIDENCED


def test_unparseable_check_result_is_referred_not_raised():
    v = verify_step("x=2", "abc")
    assert v.status is Status.REFER and "not checkable" in v.reason
    assert verify_step("x=2", "1 +").status is Status.REFER
    assert verify_step("x=2", "x=2").status is Status.REFER


def test_unparseable_check_method_is_referred_not_raised():
    v = verify_step("2+2=4", "4", check_method="x=2")
    assert v.status is Status.REFER and "not checkable" in v.reason
    assert verify_step("2+2=4", "4", check_method="1/0").status is Status.REFER


@pytest.mark.parametrize("line, result, method, status", [
    ("59(2)=118", "118", "", Status.EVIDENCED),
    ("2+2=4", "4", "", Status.EVIDENCED),
    ("2+2=5", "5", "", Status.NOT_EVIDENCED),
    ("(x+1)^2=x^2+2x+1", "x^2+2x+1", "", Status.EVIDENCED),
    ("10/2 x (108 + 126)", "1170", "", Status.EVIDENCED),
    ("x=4", "4", "", Status.EVIDENCED),
    ("59(2)=118", "118", "59(2)", Status.EVIDENCED),
])
def test_ordinary_steps_still_work(line, result, method, status):
    assert verify_step(line, result, method).status is status
