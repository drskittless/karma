"""OCR bake-off scorer: normaliser, alignment and truth-value checks (no dataset or models)."""
import pytest

from research.ocr_bakeoff.score import align, auroc, equation_truth, equivalent, normalise


@pytest.mark.parametrize("a,b", [
    (r"2x^{2}-5x+3=0", "2x^2 - 5x + 3 = 0"),
    (r"x=\frac{3}{2}", "x = 3/2"),
    (r"$x = \frac{5\pm\sqrt{25-24}}{4}$", "x = (5 ± √(25-24))/4"),
    (r"3\times 7=24", "3 × 7 = 24"),
    (r"\sin^{2}\theta+\cos^{2}\theta=1", "sin²θ + cos²θ = 1"),
    (r"\left(\frac{x+1}{2}\right)", r"\[ \left( \dfrac{x+1}{2} \right) \]"),
    (r"x^{n+1}", "x^(n+1)"),
    (r"\pi r^{2}", "πr²"),
    (r"12\div 4", "12 ÷ 4"),
    (r"\frac{(x+1)}{2}", "(x+1)/2"),
])
def test_normaliser_maps_latex_and_plain_text_together(a, b):
    assert normalise(a) == normalise(b)


def test_normaliser_keeps_real_differences():
    assert normalise(r"x^{2}") != normalise("x2")
    assert normalise(r"3\times 7=24") != normalise(r"3\times 7=21")
    assert normalise("") == ""


def test_truth_values_and_equivalence():
    assert equation_truth(normalise(r"3\times 7=24")) is False
    assert equation_truth(normalise(r"\frac{22}{7}\times 7^{2}=154")) is True
    assert equation_truth(normalise(r"x^{2}-9=(x-3)(x+3)")) is True
    assert equation_truth(normalise(r"x^{2}-9=(x-3)(x+9)")) is False
    assert equation_truth(normalise(r"x=\frac{3}{2}"), identity=False) is None
    assert equation_truth(normalise(r"\tan 45^{\circ}=1")) is True
    assert equivalent(normalise(r"\frac{3}{2}"), "1.5") is True
    assert equivalent(normalise(r"x^{2}"), normalise("x2")) is False


def test_alignment_by_order_skips_junk_and_missing_lines():
    truth = [{"canon": normalise(s), "bbox": None} for s in ["2x+3=11", "2x=8", "x=4"]]
    preds = [{"canon": normalise(s)} for s in ["Here is the text", "2x+3=11", "x=4"]]
    assert align(truth, preds) == [1, None, 2]


def test_alignment_by_bbox_iou():
    truth = [{"canon": "a", "bbox": [0, 0, 100, 20]}, {"canon": "b", "bbox": [0, 30, 100, 50]}]
    preds = [{"canon": "b", "bbox": [0, 31, 95, 52]}, {"canon": "a", "bbox": [2, 0, 100, 19]}]
    assert align(truth, preds) == [1, 0]


def test_auroc():
    assert auroc([0.9, 0.8, 0.2, 0.1], [True, True, False, False]) == 1.0
    assert auroc([0.5, 0.5], [True, False]) == 0.5
    assert auroc([0.5], [True]) is None


def test_power_towers_are_not_evaluated():
    assert equation_truth(normalise(r"{7^{2}}^{(7+6)\cdot181}=1")) is None


def test_fraction_after_a_digit_does_not_fuse_with_it():
    assert normalise(r"\div13\frac{1}{2}") == "/13(1/2)"
    assert normalise(r"x=\frac{3}{2}") == "x=3/2"
