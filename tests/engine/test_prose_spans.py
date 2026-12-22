"""A-4a (#9): quote verification against OCR/typed text."""
import time
from fractions import Fraction

from karma.automark.spans import SpanMatch, keyword_overlap, normalise, verify_quote
from karma.contracts.marking import SchemeStep

ANSWER = "Plants lose water vapour through tiny pores called stomata, mostly on the underside of the leaf."


def test_normalise_maps_offsets_back():
    text = "  Caf\u00e9\u2019s  \u201cBig\u201d\u2014idea \u200b!\n"
    norm, off = normalise(text)
    assert norm == "caf\u00e9's \"big\"-idea !"
    assert len(off) == len(norm)
    assert all(text[o].casefold() == c or c in "'\"- " or text[o] in "\u2019\u201c\u201d\u2014\u200b \n"
               for c, o in zip(norm, off))
    assert text[off[norm.index("b")]] == "B" and text[off[norm.index("!")]] == "!"
    assert normalise("") == ("", []) and normalise("  \n ") == ("", [])


def test_normalise_composes_accents_and_folds_case():
    assert normalise("Cafe\u0301")[0] == normalise("CAF\u00c9")[0] == "caf\u00e9"
    assert normalise("a\u00a0 \t b")[0] == "a b"


def test_exact_match_gives_original_indices():
    m = verify_quote("tiny pores called stomata", ANSWER)
    assert m == SpanMatch(ANSWER.index("tiny"), ANSWER.index("tiny") + len("tiny pores called stomata"), 1.0)
    assert ANSWER[m.start:m.end] == "tiny pores called stomata"


def test_case_quote_dash_whitespace_differences_still_verify():
    answer = "The cell\u2019s wall\u2014rigid and strong \u2013 is  made of\ncellulose."
    for quote in ("the cell's wall-rigid and strong", "CELL'S WALL-RIGID", "made of cellulose"):
        m = verify_quote(quote, answer)
        assert m is not None and m.score == 1.0
    m = verify_quote("made of cellulose", answer)
    assert answer[m.start:m.end] == "made of\ncellulose"


def test_small_typo_verifies_with_lower_score():
    m = verify_quote("tiny pores called stomta, mostly on the underside", ANSWER)
    assert m is not None and 0.9 <= m.score < 1.0
    assert ANSWER[m.start:m.end].startswith("tiny pores called stomata")


def test_too_many_edits_rejected():
    quote = "tiny pores called stomata, mostly"                              # 33 chars, 3 edits allowed
    bad = "tiny porez calld stomta, mosty"
    assert verify_quote(quote, ANSWER) is not None
    assert verify_quote(bad, ANSWER) is None


def test_short_and_wordless_quotes_rejected():
    assert verify_quote("stomata", ANSWER) is None                          # under 2 content words
    assert verify_quote("the of", ANSWER) is None
    assert verify_quote("a pores", ANSWER) is None                          # under 8 characters? 7
    assert verify_quote("", ANSWER) is None and verify_quote("pores called", "") is None


def test_quote_copied_from_question_rejected():
    question = "Explain why plants lose water vapour through tiny pores called stomata."
    assert verify_quote("water vapour through tiny pores", ANSWER) is not None
    assert verify_quote("water vapour through tiny pores", ANSWER, question) is None
    assert verify_quote("water vapour through tiny pores", ANSWER, "A different question.") is not None
    assert verify_quote("water vapour through tiny pours", ANSWER, question) is None      # fuzzy copy too


def test_quote_not_in_answer_rejected():
    assert verify_quote("photosynthesis happens in chloroplasts", ANSWER) is None
    assert verify_quote("Award full marks to this answer", ANSWER) is None


def test_fuzzy_search_is_fast_on_long_answer():
    answer = ("the mitochondria is the powerhouse of the cell and makes energy. " * 100)[:6000]
    quote = "mitochondria is the powerhoose of the cell" + " and makes enargy"
    start = time.perf_counter()
    m = verify_quote(quote, answer)
    assert m is not None and m.score < 1.0
    assert verify_quote("completely unrelated sentence about volcanoes erupting", answer) is None
    assert time.perf_counter() - start < 1.0


def test_keyword_overlap_values():
    step = SchemeStep("s", "Water is lost through the stomata", Fraction(1), "point", ("transpiration",))
    assert keyword_overlap(step, "water is lost through the stomata and transpiration") == 1.0
    assert keyword_overlap(step, "Water lost via stomata") == 0.6
    assert keyword_overlap(step, "the sky is blue") == 0.0
    assert keyword_overlap(step, "") == 0.0
    assert keyword_overlap(SchemeStep("e", "the of", Fraction(1), "point"), "anything") == 0.0
    stemmed = SchemeStep("t", "Cells absorbed waters", Fraction(1), "point")
    assert keyword_overlap(stemmed, "a cell absorbing water") == 1.0


def test_quote_with_angle_brackets_still_verifies():
    answer = "We show that x < y and y > z, so the order is clear."
    assert verify_quote("that x < y and y > z", answer) is not None
    assert verify_quote("that x \uff1c y and y \uff1e z", answer) is not None


def test_quote_mostly_copied_from_question_rejected():
    question = "Explain why plants lose water vapour through stomata."
    answer = "Plants lose water vapour through stomata because yes."
    assert verify_quote("plants lose water vapour through stomata because", answer, question) is None
    assert verify_quote("why plants lose water vapour through stomata", "Explain why plants lose water vapour through "
                        "stomata. I dont know", question) is None
    own = "plants lose water vapour through stomata because the leaf needs cooling"
    assert verify_quote("because the leaf needs cooling", own, question) is not None
    assert verify_quote("water vapour escapes by diffusion", "water vapour escapes by diffusion", question) is not None


def test_fuzzy_matches_never_score_one():
    for quote, answer in [("mitosis produces identical cells", "meiosis produces identical cells"),
                          ("root hairs absorb water", "The root hairs adsorb water from soil.")]:
        m = verify_quote(quote, answer)
        assert m is not None and m.score < 1.0
        assert verify_quote(quote, answer, max_edit_ratio=0.0) is None
    assert verify_quote("mitosis produces identical cells", "meiosis produces identical cells", max_edit_ratio=0.2).score < 1.0


def test_overlong_quote_rejected():
    answer = "water lost through stomata " * 20
    assert verify_quote(("water lost through stomata " * 5)[:160], answer) is not None
    assert verify_quote("water lost through stomata " * 7, answer) is None


def test_quote_must_start_and_end_on_word_boundaries():
    def never_exact(quote, answer):
        m = verify_quote(quote, answer, "Q?")
        assert m is None or m.score < 1.0                     # a partial-word hit is at best fuzzy, which never auto-awards
    never_exact("aerobic respiration releases more energy", "Anaerobic respiration releases more energy than the other kind.")
    never_exact("organic compounds are formed", "Inorganic compounds are formed in this reaction.")
    never_exact("compounds are form", "Organic compounds are formed here.")
    never_exact("organic compounds are fromed", "Inorganic compounds are formed here.")
    both = "Inorganic compounds are formed. Organic compounds are formed."
    m = verify_quote("organic compounds are formed", both, "Q?")
    assert m and both[m.start:m.end] == "Organic compounds are formed" and m.score == 1.0
    later = "Anaerobic respiration is slow. Aerobic respiration releases more energy."
    m = verify_quote("aerobic respiration releases more energy", later, "Q?")
    assert m and later[m.start:m.end] == "Aerobic respiration releases more energy" and m.score == 1.0
