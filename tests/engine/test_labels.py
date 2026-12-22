"""Word labels before the equals sign: a fitting label is read, and it never hides anything."""
from fractions import Fraction

import pytest

from karma.automark import LineReading, MathsMarker
from karma.automark.labels import step_labels
from karma.contracts.marking import MarkRequest, SchemeStep, validate_result

AREA_Q = "Find the area of a rectangle 12.5 cm long and 8 cm wide."
BOTH_Q = "Find the simple interest on 5000 at 8% a year for 3 years, and the total amount."


class Reader:
    name = "fake"

    def __init__(self, lines):
        self.lines = lines

    def read(self, image):
        return [LineReading(rf"\[{text}\]", 0.999, 0.99, None, True) for text in self.lines]


def mark(steps, answer, question=AREA_Q, latex=False):
    steps = tuple(SchemeStep(f"S{n}", d, Fraction(1), "maths_value", accepted) for n, (d, accepted) in enumerate(steps))
    how = {"answer_image": b"i"} if latex else {"answer_text": answer}
    req = MarkRequest("Q1", "maths", question, Fraction(len(steps)), steps, **how)
    result = MathsMarker(Reader(answer.split("\n"))).mark(req)
    validate_result(req, result)
    return result


AREA = [("Area", ("100", "100 cm^2"))]
INTEREST = [("Interest", ("1200",)), ("Amount", ("6200",))]


@pytest.mark.parametrize("answer", ["Area = 100 cm^2", "Area = 100", "area=100", "AREA = 100 cm^2", "Area = 12.5*8 = 100 cm^2",
                                    "Area of rectangle = 100 cm^2", "Area of the rectangle = 100", "Area = 12.5*8\n= 100 cm^2",
                                    "Area = 12.5*8\nArea = 100 cm^2", "Area = l*b\n= 12.5*8\n= 100 cm^2",
                                    "Area = l*b\nA = 100 cm^2", "Perimeter = 41 cm\nArea = 100 cm^2", "Area\n= 100 cm^2", "Area of rectangle:\n100 cm^2"])
def test_the_name_of_the_step_is_read_as_a_label(answer):
    assert mark(AREA, answer).route == "auto"


@pytest.mark.parametrize("answer", ["Area=100cm^{2}", r"Area=12.5 \times 8=100cm^{2}", r"\text{Area} = 100 \mathrm{~cm}^{2}",
                                    r"\mathrm{Area}=100", r"\text { Area } = 100", r"A r e a=100", "Areaofrectangle=100cm^{2}",
                                    r"\therefore Area=100", r"\operatorname{Area}=\frac{200}{2}"])
def test_labels_as_the_reader_returns_them(answer):
    assert mark(AREA, answer, latex=True).route == "auto"


@pytest.mark.parametrize("label", ["SI", "S.I.", "S. I.", "S I", "Interest", "Simple interest", "Simpleinterest", "I"])
@pytest.mark.parametrize("total", ["Amount", "Total amount", "A"])
def test_interest_and_amount(label, total):
    result = mark(INTEREST, f"{label} = 1200\n{total} = 6200", BOTH_Q)
    assert result.route == "auto" and result.marks == 2


def test_the_evidence_shows_the_label_as_written():
    result = mark(AREA, r"\text{Area}=100cm^{2}", latex=True)
    assert result.steps[0].evidence.startswith("evidenced: Area=100")


@pytest.mark.parametrize("answer", [
    "Perimeter = 100", "Perimeter = 100 cm^2", "Volume = 100", "Area of circle = 100", "Surface area = 100", "Half area = 100",
    "Area ≠ 100", "Area != 100", "Area == 100", "Area = not 100", "not Area = 100", "Area not = 100", "Area is not = 100",
    "Area < 100", "Area = 90", "Area = 100 cm", "Area = 100 m^2", "Area = 12.5*9 = 100", "Area = 100 = 90", "Area = 100x",
    "Area = 90\nArea = 100", "Area = 90\n100", "Area = 90\nA = 100", "A = 90\nArea = 100", "Area = 90 x\nArea = 100",
    "Area ≠ 100\nArea = 100", "Area ≠ l*b\nArea = 100", "Area < l*b\nArea = 100", "Area = 90 cm^2\n= 100 cm^2", "Area = 100 m^2\nArea = 100 cm^2", "Area = 100\nArea = 90",
    "Area = 100\n90", "Area = 100\nAns = 120", "Area = 100\nPerimeter = 120", "Area = 100\nArea = 100 inches",
    "Area = 100\nArea ≠ 100", "Area = 5 m 20 cm", "Arca = 100",
])
def test_a_label_never_hides_a_problem(answer):
    assert mark(AREA, answer).marks is None


@pytest.mark.parametrize("answer", [r"Area \neq 100", r"Area \not= 100", r"\cancel{Area=100}", r"Area=\cancel{100}", r"Area \boxed{?}100",
                                    r"\text{Area}=\text{not}100", r"\text{Perimeter}=100", r"\overline{Area}=100",
                                    "Area \\neq 100\nArea=100", "Area=100\nArea \\neq 100", "S1=100", r"\text{Area = }100 \cdot"])
def test_a_label_never_hides_a_problem_in_a_reading(answer):
    assert mark(AREA, answer, latex=True).marks is None


@pytest.mark.parametrize("answer", ["Amount = 1200\nSI = 6200", "SI = 1200\nAmount = 1200", "CI = 1200\nAmount = 6200", "SI = 1200\nSI = 6200",
                                    "Amount = 1200\nAmount = 6200", "si = 1200\nAmount = 6200", "SI = 1200\nPrincipal = 6200"])
def test_a_label_counts_only_for_its_own_step(answer):
    assert mark(INTEREST, answer, BOTH_Q).marks is None


@pytest.mark.parametrize("description, answer", [("Value of ab", "ab = 6"), ("ab", "ab = 6"), ("xy", "xy = 6"), ("abc", "abc = 6"),
                                                 ("Product xyz", "xyz = 6"), ("PQ", "PQ = 6")])
def test_products_of_variables_are_not_words(description, answer):
    assert mark([(description, ("6",))], answer, "Find ab.").marks is None


@pytest.mark.parametrize("descriptions, question, expected", [
    (["Area"], AREA_Q, {"area", "areaofrectangle", "areaoftherectangle"}),
    (["Answer"], AREA_Q, {"area", "areaofrectangle", "areaoftherectangle"}),       # the only step is what is asked
    (["Substitution", "Answer"], AREA_Q, {"substitution"}),
    (["Answer"], "Find the area and perimeter of a square.", set()),
    (["Answer"], "Find the area of a square. Find its perimeter.", set()),
    (["Area and perimeter"], AREA_Q, set()), (["Not the area"], AREA_Q, set()),
    (["Semi-perimeter"], "Find the semi-perimeter.", {"semiperimeter"}),
    (["Curved surface area"], "", {"curvedsurfacearea", "CSA"}),
    (["HCF"], "", {"highestcommonfactor", "HCF"}), (["Correct sum"], "", {"sum"}),
    (["Interest"], "simple interest and compound interest", {"interest"}),
    (["Compound interest"], "simple interest and compound interest", {"compoundinterest", "CI"}),
    (["Area", "Area"], "", set()), (["Value of x"], "Solve x + 1 = 2.", {"value", "valueofx", "valueofthex"}),
])
def test_which_labels_name_a_step(descriptions, question, expected):
    steps = tuple(SchemeStep(f"S{n}", d, Fraction(1), "maths_value", ("1",)) for n, d in enumerate(descriptions))
    found = step_labels(MarkRequest("Q", "maths", question or "q", Fraction(len(steps)), steps, answer_text="1"))
    assert set().union(*found.values()) == expected


def test_long_labels_are_handled_quickly():
    import time
    for text in ("a" * 20000, " " * 19000 + "Area = 100", "\\text{" * 3000, "Area" + " " * 19000 + "= 100", "S." * 9000 + "=1"):
        t0 = time.perf_counter()
        assert mark(AREA, "Area = 100\n" + text).marks in (None, 1)
        assert time.perf_counter() - t0 < 3
