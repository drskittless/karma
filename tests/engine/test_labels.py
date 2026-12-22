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
    (["Answer"], AREA_Q, {"answer"}),                                               # never guessed from the question
    (["Area"], "Find the area of a square. Find its perimeter.", {"area"}),
    (["Area"], "The area of a circle is 154. A square is inscribed in it. Find its area.", {"area"}),
    (["Area of the shaded region"], AREA_Q, {"area", "areaofshadedregion", "areaoftheshadedregion"}),
    (["Profit %"], "", set()), (["Profit per cent"], "", {"profitpercent"}), (["Area (cm^2)"], "", set()),
    (["Amount"], "the total amount", {"amount", "totalamount"}), (["Amount"], "the amount of tax", {"amount"}),
    (["Amount of tax"], "the total amount", {"amountoftax", "amountofthetax"}), (["lbh"], "", set()), (["Sum"], "", {"sum"}),
    (["Area and perimeter"], AREA_Q, set()), (["Not the area"], AREA_Q, set()),
    (["Semi-perimeter"], "Find the semi-perimeter.", {"semiperimeter"}),
    (["Curved surface area"], "", {"curvedsurfacearea", "CSA"}),
    (["HCF"], "", {"highestcommonfactor", "HCF"}), (["Correct sum"], "", {"sum"}),
    (["Interest"], "simple interest and compound interest", {"interest"}),
    (["Interest"], "simple interest at a rate of interest of 8%", {"interest", "simpleinterest", "SI"}),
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
        assert time.perf_counter() - t0 < 10        # about 1 s here; a slow pattern takes minutes


@pytest.mark.parametrize("description, value, question, answer", [
    ("Profit %", "20", "", "Profit = 20"), ("Profit (%)", "20", "", "Profit = 20"), ("Profit per cent", "20", "", "Profit = 20"),
    ("Answer", "20", "A pen is bought for Rs 50 and sold for Rs 60. Find the profit per cent.", "Profit = 20"),
    ("Loss per cent", "20", "", "Loss = 20"), ("Discount %", "10", "", "Discount = 10"), ("Hypotenuse^2", "25", "", "Hypotenuse = 25"),
    ("Side² = 25", "25", "", "Side = 25"), ("Length × breadth", "100", "", "Length = 100"), ("Speed × time", "120", "", "Speed = 120"),
    ("Distance ÷ time", "60", "", "Distance = 60"), ("Perimeter ÷ 2", "20", "", "Perimeter = 20"),
    ("Perimeter (semi)", "20", "", "Perimeter = 20"), ("Semi-perimeter", "20", "", "Perimeter = 20"),
    ("Length – breadth", "5", "", "Length = 5"), ("Curved surface area", "20", "", "Total surface area = 20"),
    ("Curved surface area", "20", "", "TSA = 20"), ("Increase in area", "20", "", "Area = 20"), ("Ratio of areas", "2", "", "Area = 2"),
    ("New area", "20", "", "Area = 20"), ("Sum of squares", "50", "", "Sum = 50"), ("Square of side", "25", "", "Square = 25"), ("Final velocity", "20", "", "Velocity = 20"), ("Cost price", "20", "", "SP = 20"),
    ("Probability", "5/8", "The probability of red is 3/8. What is the probability that the ball is blue?", "Probability of red = 5/8"),
    ("Area", "98", "The area of a circle is 154 cm^2. A square is inscribed in it. Find its area.", "Area of circle = 98"),
    ("Speed", "60", "The speed of the car is 50. Find the speed of the train.", "Speed of car = 60"),
    ("Area", "121", "The area of a square is 100. Its side grows by 1. Find the new area.", "Area of square = 121"),
    ("Answer", "6200", "Find the simple interest on 5000 at 8% for 3 years. How much does he pay back in all?", "SI = 6200"),
    ("Answer", "40", "Find the area of a square of side 10 cm. Also determine its perimeter.", "Area = 40"),
    ("Amount of tax", "180", "", "Total amount = 180"), ("Amount of tax", "180", "", "Amount = 180"),
    ("Interest", "1298.56", "Ram borrows 5000 at 8% simple interest. Shyam borrows it at 8% interest compounded annually. "
     "Find the interest Shyam pays.", "SI = 1298.56"),
    ("Interest", "1298.56", "Find the simple interest and the interest when it is added yearly.", "SI = 1298.56"),
])
def test_the_name_of_another_quantity_is_never_a_label(description, value, question, answer):
    steps = [(description, (value,))]
    assert mark(steps, answer, question or "Work it out.").marks is None
    assert mark(steps, answer.replace(" ", ""), question or "Work it out.", latex=True).marks is None


@pytest.mark.parametrize("before", ["90 = Area", "2 Area = 180", "Area = l*b\n= 90 cm^2", "Area\n= 90", "Area:\n90 cm^2", "Required area = 90", "So Area = 90",
                                    "1. Area = 90", "Total area = 90", "Area is not 100", "∴ Area = 90", "Area = l*b = 90"])
def test_another_value_before_the_answer_goes_to_the_teacher(before):
    assert mark(AREA, before + "\nArea = 100 cm^2").marks is None


@pytest.mark.parametrize("after", ["Area = l*b*120", "Area = l*b", "Area = P*R*T", "Area = 120", "Area\n120", "Area\n= 120", "Area = 120 x", "120 = Area"])
def test_another_value_after_the_answer_goes_to_the_teacher(after):
    assert mark(AREA, "Area = 100 cm^2\n" + after).marks is None
    assert mark(AREA, "100 cm^2\n" + after).marks is None


def test_other_ways_of_hiding_a_value():
    for answer in ("Area ~= 100", "Area ~ = 100", "Area -= 100", "Area - = 100"):
        assert mark(AREA, answer).marks is None
    assert mark(AREA, "Area-=100", latex=True).marks is None
    assert mark(INTEREST, "1200 = Amount\nSI = 1200\nAmount = 6200", BOTH_Q).marks is None
    assert mark(INTEREST, "90 = S.I.\nSI = 1200\nAmount = 6200", BOTH_Q).marks is None
    assert mark([("Radius²", ("49",)), ("Answer", ("7",))], "Radius = 49\nr = 7").marks is None


@pytest.mark.parametrize("answer", ["SI = PRT/100\n= 5000*8*3/100\n= 1200\nAmount = P + SI\n= 5000 + 1200\n= 6200",
                                    "SI = (P*R*T)/100\nSI = 5000*8*3/100 = 1200\nAmount = 5000 + 1200 = 6200",
                                    "Simple interest = 1200\nTotal amount = 6200"])
def test_ordinary_working_with_formulas_is_marked(answer):
    assert mark(INTEREST, answer, BOTH_Q).marks == 2
    assert mark(AREA, "Area = l × b\n= 12.5 × 8\n= 100 cm^2").marks == 1
    latex = "SI=\\frac{P \\times R \\times T}{100}\n=\\frac{5000 \\times 8 \\times 3}{100}\n=1200\nAmount=P+SI\n=5000+1200=6200"
    assert mark(INTEREST, latex, BOTH_Q, latex=True).marks == 2
    assert mark(AREA, r"Area=l \times b" + "\nArea=12.5 \\times 8=100cm^{2}", latex=True).marks == 1


@pytest.mark.parametrize("answer", ["SI = P + I\n= 6200\nSI = 1200", "SI = 1200\nSI\n= 6200", "SI = P + I\n= 6200\nSI = 1200\nAmount = 6200",
                                    "Amount = P*R*T/100\n= 1200\nAmount = 6200", "SI = 1200\nAmount = P+SI\n= 1200\nAmount = 6200",
                                    "Amount\n= 1200\nSI\n= 6200", "SI = PRT/100\n= 1200\n= 6200"])
def test_a_value_under_a_label_counts_only_for_that_step(answer):
    assert mark(INTEREST, answer, BOTH_Q).marks is None
    assert mark(INTEREST, answer.replace(" ", ""), BOTH_Q, latex=True).marks is None


@pytest.mark.parametrize("line", ["l × b ⇒ 90", "l × b → 90", "l × b ≈ 90 cm^2", "l × b : 90", "l × b , 90", "l × b is 90", "l × b (90)", "l*b 90",
                                  "l × b × 90", "90 (l × b)", "90 + a*b", "l × b ; 9 × 10", "l × b ≠ 100", "not l × b", "l × b 4", "4 cm", "4 rupees",
                                  "ninety", "ten", "l × b = 90", "ninety + ten", "x"])
def test_a_formula_that_states_a_value_is_not_skipped(line):
    assert mark(AREA, f"Area = {line}\nArea = 100").marks is None


@pytest.mark.parametrize("below", ["90", "90 cm^2", "⇒ 90", "(90)", "-90", "√8100"])
@pytest.mark.parametrize("above", ["Area = l*b", "Area:"])
def test_a_value_on_the_line_under_a_label_is_noticed(above, below):
    assert mark(AREA, f"{above}\n{below}\nArea = 100").marks is None


@pytest.mark.parametrize("name, before", [("Sum", "So sum = 90"), ("Sum", "Total sum = 90"), ("Sum", "Sum is not 100"), ("Sum", "90 = Sum"),
                                          ("Sum", "2 Sum = 180"), ("Age", "Present age = 9"), ("Tax", "Tax to pay = 9")])
def test_short_names_are_noticed_anywhere_on_a_line(name, before):
    assert mark([(name, ("100",))], f"{before}\n{name} = 100").marks is None


@pytest.mark.parametrize("name, formula", [
    ("Area", "πr^2"), ("Area", "πr²"), ("Area", "side^2"), ("Area", "lb"), ("Area", "1/2 bh"), ("Area", "1/2 × b × h"), ("Area", "22/7 × r × r"),
    ("Perimeter", "4a"), ("Perimeter", "4 × side"), ("Perimeter", "2l + 2b"), ("Perimeter", "2(l + b)"), ("Speed", "Distance/Time"),
    ("Speed", "D/T"), ("Profit", "SP - CP"), ("Profit", "S.P. - C.P."), ("Curved surface area", "2πrh"), ("Volume", "πr²h"),
    ("Volume", "lbh"), ("Interest", "prt/100"), ("Mean", "sum/number")])
def test_ordinary_formulas_before_the_answer_are_skipped(name, formula):
    assert mark([(name, ("100",))], f"{name} = {formula}\n= 100").marks == 1
    tex = formula.replace(" ", "").replace("π", "\\pi ").replace("×", "\\times ").replace("²", "^{2}").replace("1/2", "\\frac{1}{2}")
    assert mark([(name, ("100",))], f"{name.replace(' ', '')}={tex}\n=100", latex=True).marks == 1


@pytest.mark.parametrize("value", ["4π", "2π", "3/4 π", "π/4", "4π cm^2", "2 hr", "2 yr", "4 l", "3 ml", "3 ft", "3 in", "4 ha", "4 dm", "½ h", "2½ h",
                                   "(3/4) m", "(4) cm", "3² cm²", "l × b (4)", "(l×b)4"])
def test_a_small_value_is_not_a_formula(value):
    assert mark([("Volume", ("90",))], f"Volume = {value}\nVolume = 90").marks is None


@pytest.mark.parametrize("value", [r"4\pi", r"\frac{\pi}{4}", "4hr", "4l", r"\frac{3}{2}h", r"\frac{100}{4}cm^{2}", "{100}m^{2}", "4^{2}cm^{2}",
                                   r"l\times b4"])
def test_a_small_value_is_not_a_formula_in_a_reading(value):
    assert mark([("Volume", ("90",))], f"Volume={value}\nVolume=90", latex=True).marks is None


@pytest.mark.parametrize("below", ["= π", "= ninety", "+90", ".9", "≈ 90", "[90]"])
def test_other_values_under_a_label_are_noticed(below):
    assert mark(AREA, f"Area:\n{below}\nArea = 100").marks is None


@pytest.mark.parametrize("name, answer", [("Area", "Area\n= πr²\n= 100"), ("Interest", "Interest\n= PRT/100\n= 100"), ("Area", "Area\n= 1/2 × b × h\n= 100"),
                                          ("Perimeter", "Perimeter = l + b + l + b\n= 2(l + b)\n= 100")])
def test_a_formula_under_a_label_is_skipped(name, answer):
    assert mark([(name, ("100",))], answer).marks == 1


@pytest.mark.parametrize("latex", [False, True])
@pytest.mark.parametrize("answer", [
    "Interest = 1200\nI = 6200", "SI = 1200\nI = 6200", "S.I. = 1200\nI = 6200", "Simple interest = 1200\nI = 6200", "Amount = 6200\nA = 1200",
    "Total amount = 6200\nA = 1200", "I = 6200\nInterest = 1200", "A = 1200\nAmount = 6200", "Interest = 1200\ni = 6200",
    "Interest = 1200\n6200 = I", "Interest = 1200\n2I = 12400", "Interest = 1200\nI = 5000 + 1200 = 6200", "Interest = 1200\nI = 5000 + 1200\n= 6200",
    "Interest = PRT/100\n= 1200\nI = 6200", "Interest = 1200\nI = 6200\nAmount = 6200", "SI = 1200\nI = 6200\nAmount = 6200",
    "I = 6200\nSI = 1200\nAmount = 6200", "SI = 1200\nAmount = 6200\nI = 6200", "SI = 1200\nAmount = 6200\nA = 1200",
    "a = 1200\nSI = 1200\nAmount = 6200", "i = 6200\nSI = 1200\nA = 6200",
    "1200 = a\nSI = 1200\nAmount = 6200"])
def test_the_letter_of_a_label_belongs_to_the_same_step(answer, latex):
    assert mark(INTEREST, answer.replace(" ", "") if latex else answer, BOTH_Q, latex=latex).marks is None


@pytest.mark.parametrize("latex", [False, True])
@pytest.mark.parametrize("answer", ["SI = 1200\nA = 6200", "I = 1200\nAmount = 6200", "Interest = 1200\nI = 1200\nA = 6200", "SI = 1200\nI = 1200\nA = 6200",
                                    "Interest = PRT/100\nI = 1200\nA = 6200", "I = 5000*8*3/100\nInterest = 1200\nAmount = 6200\nA = 6200"])
def test_a_letter_that_agrees_with_its_label_is_marked(answer, latex):
    assert mark(INTEREST, answer.replace(" ", "") if latex else answer, BOTH_Q, latex=latex).marks == 2


def test_a_letter_two_labels_share():
    steps = [("Speed", ("60",)), ("Side", ("5",))]
    assert mark(steps, "Speed = 60\nSide = 5").marks == 2
    assert mark(steps, "Speed = 60\nS = 60\nSide = 5").marks == 2
    for answer in ("Speed = 60\nS = 5", "S = 60\nSide = 5", "Speed = D/T\nSide = l + b\nS = 60\nS = 5", "Speed = 60\nSide = 5\nS = 7"):
        assert mark(steps, answer).marks is None


def test_letters_without_a_label_are_free():
    roots = [("First root", ("5",)), ("Second root", ("7",))]
    assert mark(roots, "x = 5\nx = 7", "Solve.").marks == 2
    assert mark(roots, "x = 5\nx = 7", "Solve.", latex=True).marks == 2
    assert mark(AREA, "a = 10\nArea = 10*10 = 100").marks == 1          # the side, not the area
    assert mark([("Side", ("10",)), ("Area", ("100",))], "Side = 10\nArea = 100").marks == 2
