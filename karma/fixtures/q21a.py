"""Scheme fixture: CBSE Class X Mathematics Standard (041) SQP 2025-26, Section B, Q21.

Transcribed from the official marking scheme, page 4 of 12:
  <KARMA_DATA_DIR>/datasets/cbse/classx_2025-26/MathsStandard-MS.pdf
  (A) n=60, a=8, d=2;  t60 = 8 + 59(2) = 126  [1/2]
      t51 = 108                                [1/2]
      t51 + ... + t60 = 10/2 (108 + 126) = 1170 [1]
  OR
  (B) 230 = 6 + (n-1)7 gives n = 33            [1]
      Middle term = t17 = 6 + (16)(7) = 118    [1]
Development use only. The choice rule is REFER until the authority confirms the actual OR instruction
(../KARMA_DOCS/reference/PROJECT_SPEC.md, open question 8).
"""
from __future__ import annotations

from fractions import Fraction

from karma.fixtures.synthetic import SET_ID
from karma.marking.scheme import ChoiceRule, Option, Question, Scheme, Step

Q21 = Question(
    "Q21",
    (
        Option("A", (
            Step("A1", 1, "t60 = 8 + 59 x 2 = 126", check_result="126", check_method="8 + 59*2"),
            Step("A2", 1, "t51 = 108", check_result="108"),      # scheme shows the value only
            Step("A3", 2, "sum of last ten terms = 10/2 x (108 + 126) = 1170", prerequisites=("A1", "A2"),
                 check_result="1170", check_method="10/2*(108 + 126)"),
        )),
        Option("B", (
            # Equation solving is outside the chain checker's scope: no check fields, so M12 refers it.
            Step("B1", 2, "230 = 6 + (n-1)7 gives n = 33"),
            Step("B2", 2, "middle term t17 = 6 + 16 x 7 = 118", prerequisites=("B1",)),
        )),
    ),
    choice_rule=ChoiceRule.REFER_IF_MULTIPLE,
)

Q22 = Question(   # second question so booklet-level totals and pending states can be tested
    "Q22",
    (Option("A", (
        Step("S1", 2, "A+B = 90 and A-B = 30"),
        Step("S2", 2, "A = 60, B = 30", prerequisites=("S1",)),
    )),),
)


def scheme(signed: bool = True, version: str = "v1") -> Scheme:
    s = Scheme(SET_ID, version, Fraction(1, 2), (Q21, Q22), author="lead_maths",
               source="cbseacademic.nic.in SQP 2025-26 MathsStandard-MS.pdf p4")
    if signed:
        s.review("second_reviewer")
        s.sign("subject_head")
    return s
