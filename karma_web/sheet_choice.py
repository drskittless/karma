"""Prepares a multiple-choice answer for the choice marker (Answer Sheet Tester). Pure.

The page reading is used, not a second reading of a small cut-out: the same model reads short letters far better with
the rest of the page around them. The marker accepts nothing beside the letter except the option's own text, so the
student's labels ("Q3.", "Ans 3.") are taken off, and the text is matched to the option although single characters were
misread. The letter itself is never changed or guessed."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

SIMILAR = 0.6                               # how much of the option's text must be readable
_WIDE = str.maketrans("（）：。．·•", "():....")
_LETTER = re.compile(r"\(\s*([A-D])\s*\)|([A-D])\s*\)")
_LABEL_ONLY = re.compile(r"\W*[^\W\d]{0,4}\s*[.:]?\s*\d{1,3}\s*[.:)]*\W*")


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.translate(_WIDE).lower())


def similar(text: str, value: str) -> bool:
    a, b = _plain(text), _plain(value)
    if len(b) < 3 or a.isdigit() and b.isdigit() and len(a) == len(b):      # 12 for 13 is another answer
        return a == b and bool(b)
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= SIMILAR


def split(line: str) -> tuple[str, str] | None:
    """(letter, text after it) when the line starts with an option letter, maybe behind a label such as "Ans 3."."""
    text = line.translate(_WIDE).strip()
    m = _LETTER.search(text)
    if not m:
        return None
    label = text[:m.start()].strip()
    if label and not (len(label) <= 9 and (re.search(r"\d", label) or label.endswith("."))):     # "not (B)" is no label
        return None
    return (m.group(1) or m.group(2)), text[m.end():].strip()


def tidy(lines: list[dict], letter: str, values: tuple[str, ...]) -> list[tuple[str, float]]:
    """(text, confidence) lines for the marker. `values`: what the paper and the scheme print for the right option."""
    raw = [(ln["text"], ln["confidence"]) for ln in lines if ln["text"].strip()]
    first = next((i for i, (t, _) in enumerate(raw) if split(t)), None)
    if first is None:
        return raw
    before = [(t, c) for t, c in raw[:first] if not _LABEL_ONLY.fullmatch(t.translate(_WIDE).strip())]
    after = raw[first + 1:]
    found, rest = split(raw[first][0])
    if any(split(t) for t, _ in after):                     # a second letter: the marker must see it
        return before + [(f"({found}) {rest}", raw[first][1])] + [(f"({s[0]}) {s[1]}" if (s := split(t)) else t, c) for t, c in after]
    whole = " ".join([rest, *(t for t, _ in after)]).strip()
    value = next((v for v in values if similar(whole, v)), None) if found == letter else None
    if value is not None:                                   # its own text, a character or two misread
        return before + [(f"({found}) {value}", raw[first][1])]
    return before + [(f"({found}) {rest}", raw[first][1])] + after
