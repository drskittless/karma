"""Evidence checking: a model's quote counts only when it is found in the answer text."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from karma.contracts.marking import SchemeStep

from .prompt import MAX_QUOTE_CHARS

MIN_QUOTE_CHARS = 8
MIN_QUOTE_WORDS = 2
MAX_EDIT_FRACTION = 0.10
COPIED_RUN = 3                  # words in a row that also occur in the question count as copied from it
_QUOTES = {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'", "`": "'",
           "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"'}
_DASHES = dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-")
_STOP = frozenset("a an the of to in on at by for from with and or but is are was were be been being it its this that "
                  "these those as into than then so such not no do does did has have had can may will which who what "
                  "when where how also their there they them he she his her we our you your i".split())
_WORD = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class SpanMatch:
    start: int          # index into the ORIGINAL answer
    end: int            # exclusive
    score: float        # 1.0 exact, else 1 - edits/len(quote)


def normalise(text: str) -> tuple[str, list[int]]:
    """NFKC, casefold, plain quotes/dashes, no invisible characters, single spaces. Returns the text and, for each
    output character, the index of the original character it came from."""
    out: list[str] = []
    offsets: list[int] = []
    i, n = 0, len(text)
    while i < n:
        j = i + 1
        while j < n and unicodedata.combining(text[j]):
            j += 1                                          # keep a base character with its accents
        for ch in unicodedata.normalize("NFKC", text[i:j]).casefold():
            ch = _QUOTES.get(ch) or _DASHES.get(ch) or ch
            if ch.isspace():
                if out and out[-1] != " ":
                    out.append(" ")
                    offsets.append(i)
            elif unicodedata.category(ch) not in ("Cc", "Cf", "Cs", "Co", "Cn"):
                out.append(ch)
                offsets.append(i)
        i = j
    if out and out[-1] == " ":
        out.pop()
        offsets.pop()
    return "".join(out), offsets


def _original_end(answer: str, index: int) -> int:
    end = index + 1
    while end < len(answer) and unicodedata.combining(answer[end]):
        end += 1
    return end


def _words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text) if w not in _STOP]


def _best_end(pattern: str, text: str, k: int) -> tuple[int, int] | None:
    """Myers/Hyyro bit-parallel search: (end index, edits) of the leftmost best approximate match, or None."""
    m = len(pattern)
    peq: dict[str, int] = {}
    for i, ch in enumerate(pattern):
        peq[ch] = peq.get(ch, 0) | (1 << i)
    mask, high = (1 << m) - 1, 1 << (m - 1)
    pv, mv, score = mask, 0, m
    best: tuple[int, int] | None = None
    for j, ch in enumerate(text):
        eq = peq.get(ch, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph = (mv | ~(xh | pv)) & mask
        mh = pv & xh
        if ph & high:
            score += 1
        elif mh & high:
            score -= 1
        ph, mh = (ph << 1) & mask, (mh << 1) & mask
        pv = (mh | ~(xv | ph)) & mask
        mv = ph & xv
        if score <= k and (best is None or score < best[1]):
            best = (j, score)
    return best


def _start_of(pattern: str, text: str, end: int, k: int) -> int:
    """Start of the shortest approximate match of ``pattern`` ending at ``end`` (small window, plain DP)."""
    m = len(pattern)
    lo = max(0, end + 1 - m - k)
    window = text[lo:end + 1]
    prev = [(0, lo + c) for c in range(len(window) + 1)]     # (cost, start); row 0 may start anywhere
    for i in range(1, m + 1):
        row = [(i, lo)]
        for c in range(1, len(window) + 1):
            sub = prev[c - 1][0] + (pattern[i - 1] != window[c - 1]), prev[c - 1][1]
            dele, ins = (prev[c][0] + 1, prev[c][1]), (row[c - 1][0] + 1, row[c - 1][1])
            row.append(min(sub, dele, ins, key=lambda t: (t[0], -t[1])))
        prev = row
    return prev[len(window)][1]


def _remaining_words(nq: str, nquestion: str) -> list[str]:
    """Content words of the quote left after removing runs of COPIED_RUN or more words found in the question."""
    words, qwords = _WORD.findall(nq), _WORD.findall(nquestion)
    grams = {tuple(qwords[i:i + COPIED_RUN]) for i in range(len(qwords) - COPIED_RUN + 1)}
    copied = [False] * len(words)
    for i in range(len(words) - COPIED_RUN + 1):
        if tuple(words[i:i + COPIED_RUN]) in grams:
            copied[i:i + COPIED_RUN] = [True] * COPIED_RUN
    return [w for w, c in zip(words, copied) if not c and w not in _STOP]


def _on_word_edges(text: str, start: int, end: int) -> bool:
    return (start == 0 or not text[start - 1].isalnum()) and (end == len(text) or not text[end].isalnum())


def _find_whole_words(text: str, needle: str) -> int:
    """Index of the first occurrence of ``needle`` that starts and ends on word boundaries, else -1
    ("aerobic ..." must not verify inside "anaerobic ...")."""
    at = text.find(needle)
    while at >= 0 and not _on_word_edges(text, at, at + len(needle)):
        at = text.find(needle, at + 1)
    return at


def verify_quote(quote: str, answer: str, question_text: str = "",
                 max_edit_ratio: float = MAX_EDIT_FRACTION) -> SpanMatch | None:
    """Locate ``quote`` in ``answer``: exact after normalising (score 1.0), else within ``max_edit_ratio`` edits
    (score below 1.0; use only to lower confidence). None when not verified, when the quote is too long or too
    short to mean anything, or when it is mostly copied from the question."""
    if len(quote or "") > MAX_QUOTE_CHARS:
        return None
    nq, _ = normalise(quote or "")
    if len(nq) < MIN_QUOTE_CHARS or len(_words(nq)) < MIN_QUOTE_WORDS:
        return None
    nquestion = normalise(question_text)[0] if question_text else ""
    if nquestion and (nq in nquestion or len(_remaining_words(nq, nquestion)) < MIN_QUOTE_WORDS):
        return None
    na, off = normalise(answer or "")
    at = _find_whole_words(na, nq)
    if at >= 0:
        first, last, score = at, at + len(nq) - 1, 1.0
    else:
        k = int(len(nq) * max(0.0, max_edit_ratio))
        if k == 0 or len(na) == 0:
            return None
        hit = _best_end(nq, na, k)
        if hit is None:
            return None
        last, edits = hit
        first = _start_of(nq, na, last, k)
        first0, last0 = first, last
        while first > 0 and na[first - 1].isalnum():        # a fuzzy span grows to whole words; growth costs score
            first -= 1
        while last + 1 < len(na) and na[last + 1].isalnum():
            last += 1
        grown = first0 - first + last - last0
        if nquestion and na[first:last + 1] in nquestion:
            return None
        score = max(0.0, 1.0 - (edits + grown) / len(nq))
    return SpanMatch(off[first], _original_end(answer, off[last]), score)


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[:-len(suffix)]
    return word


def _stems(text: str) -> set[str]:
    return {_stem(w) for w in _words(normalise(text)[0])}


def keyword_overlap(step: SchemeStep, text: str) -> float:
    """Share of the step's content keywords (description and accepted phrases) that appear in ``text``."""
    keywords = _stems(" ".join((step.description, *step.accepted)))
    return len(keywords & _stems(text)) / len(keywords) if keywords else 0.0


def scheme_word_share(steps, text: str) -> tuple[int, int]:
    """(content words of ``text`` that are scheme keywords, content words that are not): keyword-stuffing check."""
    keywords = set().union(*(_stems(" ".join((s.description, *s.accepted))) for s in steps)) if steps else set()
    words = [_stem(w) for w in _words(normalise(text)[0])]
    hits = sum(1 for w in words if w in keywords)
    return hits, len(words) - hits
