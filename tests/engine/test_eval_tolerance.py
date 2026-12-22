from fractions import Fraction as F

import pytest

from eval.tolerance import tolerance, within


@pytest.mark.parametrize("maximum,expected", [
    (F(1, 2), F(1, 2)), (1, F(1, 2)), (2, F(1, 2)), (3, F(1, 2)), (4, F(1, 2)), (5, F(1, 2)),
    (F(11, 2), 1), (6, 1), (10, 1), (11, F(3, 2)), (80, 8),
])
def test_tolerance_table(maximum, expected):
    assert tolerance(F(maximum)) == expected


def test_five_versus_five_and_a_half_edge():
    assert tolerance(F(5)) == F(1, 2) and tolerance(F(11, 2)) == 1


def test_within_is_inclusive_and_symmetric():
    assert within(F(3), F(7, 2), F(5)) and within(F(7, 2), F(3), F(5))
    assert not within(F(3), F(4), F(5))
    assert within(F(0), F(1), F(10)) and not within(F(0), F(3, 2), F(10))


@pytest.mark.parametrize("call", [
    lambda: tolerance(5.0), lambda: within(1.0, F(1), F(5)), lambda: within(F(1), 1.0, F(5)),
    lambda: within(F(1), F(1), 5.0), lambda: tolerance(True),
])
def test_floats_rejected(call):
    with pytest.raises(TypeError):
        call()


def test_non_positive_maximum_rejected():
    with pytest.raises(ValueError):
        tolerance(F(0))
