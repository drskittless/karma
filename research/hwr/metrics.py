"""Reading-error metrics for handwriting recognition: character and word error rate (CER / WER).

CER = edit distance between recognised and true text / number of true characters. Lower is better; 0.10 means
roughly one wrong character in ten. Whitespace runs are collapsed and case is kept (case matters in maths).
"""
from __future__ import annotations

import re


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def edit_distance(a, b) -> int:
    """Levenshtein distance over two sequences (strings or token lists)."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def cer(hyp: str, ref: str) -> float:
    ref, hyp = _norm(ref), _norm(hyp)
    return edit_distance(hyp, ref) / max(1, len(ref))


def wer(hyp: str, ref: str) -> float:
    r, h = _norm(ref).split(), _norm(hyp).split()
    return edit_distance(h, r) / max(1, len(r))
