"""Word labels before an equals sign: is `Area` in `Area = 100` the name of what this step asks for?

A word counts as a label only when it is the step's own name in the scheme, or a standard short form of it. Any other
word is left in the line, where the checker cannot read it and the answer goes to the teacher.
"""
from __future__ import annotations

import re
from collections import Counter

from karma.contracts.marking import MarkRequest

_WRAPPER = re.compile(r"\\(?:text|mathrm|operatorname|textbf|mathbf|textit|mathit|textrm)\s*\{([A-Za-z.\s~]*)\}")
_SPACE = re.compile(r"\\[,;: ]|\\q?quad|[\s~]")
_LABEL = re.compile(rf"(?:{_WRAPPER.pattern}|[A-Za-z.-]|{_SPACE.pattern})+")
_PREFIX = re.compile(r"\\\[|\\therefore(?![A-Za-z])|\\Rightarrow(?![A-Za-z])|\$|\s")
_CUT = re.compile(r"\b(?:of|in|for|from|using|with|by|to|at|on|after|when|if|is|per|given|that|which)\b|[^a-z\s.-]")
_SEVERAL = re.compile(r"\b(?:and|or|not|no)\b|[,;/&+]")
_FILLER = {"the", "a", "an", "its", "find", "finds", "finding", "calculate", "calculates", "calculating", "compute",
           "computes", "gets", "states", "correct", "correctly", "final", "required"}
_ARTICLE = {"the", "a", "an", "given", "this", "that"}
_SHORT = {                                  # standard short forms; written in capitals, with or without full stops
    "SI": "simple interest", "CI": "compound interest", "CP": "cost price", "SP": "selling price", "MP": "marked price",
    "CSA": "curved surface area", "LSA": "lateral surface area", "TSA": "total surface area",
    "HCF": "highest common factor", "LCM": "lowest common multiple", "GCD": "greatest common divisor",
}
_OTHER_FULL = {"LCM": "least common multiple"}
_GENERIC = {"answer", "result", "step", ""}
_ALPHABET = "abcdefghijklmnopqrstuvwxyz"
MAX_LABEL = 80


def _squeeze(words: str) -> str:            # the reader returns `Areaofrectangle` for `Area of rectangle`
    return re.sub(r"[^a-z]", "", words.lower())


def _head(text: str) -> str:
    """The quantity a description or question names: `Area of the rectangle` gives `area`; `?` when it names several."""
    text = text[:300].lower()
    if _SEVERAL.search(text):
        return "?"
    return " ".join(w for w in _CUT.split(text, maxsplit=1)[0].replace("-", " ").split() if w not in _FILLER)


def _of(name: str, text: str) -> set[str]:
    """What the text says the quantity belongs to: `area of a rectangle` gives {`rectangle`}."""
    words, n, out = re.findall(r"[a-z]+", text[:20_000].lower()), len(name.split()), set()
    for i in range(len(words) - n - 1):
        if words[i:i + n] == name.split() and words[i + n] == "of":
            rest = [w for w in words[i + n + 1:i + n + 4] if w not in _ARTICLE]
            out.add(rest[0] if rest else "")
    return out


def _names(description: str, question: str, single: bool) -> set[str]:
    """Labels that name this step: words squeezed to lower case, short forms in capitals."""
    name = _head(description)
    if name in _GENERIC and single:         # the only step is the answer, so the question names it
        asked = re.findall(r"\b(?:find|calculate|compute|what is|work out)\s([^.?!]*)", question[:20_000].lower())
        name = _head(asked[0]) if len(asked) == 1 else "?"
    if name.upper() in _SHORT:
        name = _SHORT[name.upper()]
    if name == "?" or name in _GENERIC:
        return set()
    everything = f"{description[:300]} {question[:20_000]}".lower()
    full = {name}
    kinds = [k for k in ("simple", "compound") if re.search(rf"\b{k}\b", everything)]
    if name in ("interest", "simple interest", "compound interest") and len(kinds) == 1:
        full = {"interest", f"{kinds[0]} interest"} if name in ("interest", f"{kinds[0]} interest") else {name}
    if name in ("amount", "total amount"):
        full = {"amount", "total amount"}
    short = {s for s, words in _SHORT.items() if words in full or _OTHER_FULL.get(s) in full}
    belongs = _of(name, everything)
    if len(belongs) == 1:
        full |= {f"{n} {of} {thing}" for n in set(full) for of in ("of", "of the") for thing in belongs if thing}
    # `abc` or `xy` would be algebra, whatever the scheme calls it
    return {w for w in map(_squeeze, full) if len(w) > 2 and w not in _ALPHABET} | short


def step_labels(req: MarkRequest) -> dict[str, set[str]]:
    """For each step, the labels that name it. A name two steps share names neither."""
    names = {s.id: _names(s.description or "", req.question_text or "", len(req.steps) == 1) for s in req.steps}
    count = Counter(n for found in names.values() for n in found)
    return {step: {n for n in found if count[n] == 1} for step, found in names.items()}


def split_label(text: str, labels: dict[str, set[str]]) -> tuple[str, str, frozenset]:
    """(line with the label as one letter, the label as written, ids of the steps it names).

    The ids are empty when the line does not start with a step's name. The new line is empty when it does but no equals
    sign follows (`Area ≠ 100`): the caller must not overlook such a line. One letter is what a student could have
    written instead, so `Area = 90`, then `A = 100` is seen as two values for one thing.
    """
    start = 0
    while m := _PREFIX.match(text, start, start + 40):
        start = m.end()
    m = _LABEL.match(text, start, start + MAX_LABEL)
    if not m:
        return "", "", frozenset()
    label = _SPACE.sub(" ", _WRAPPER.sub(r"\1", m[0])).strip()
    short = re.sub(r"[. ]", "", label)
    steps = frozenset(s for s, names in labels.items()
                      if short in names & _SHORT.keys() or ("." not in label and _squeeze(label) in names))
    rest = text[m.end():]
    if not re.search(r"[^\s:.$\\\]]", rest[:200]):       # a heading, such as `Area` on its own line
        return "", "", frozenset()
    if not steps or not rest.startswith("=") or rest.startswith("=="):
        return "", label, steps
    return f"{text[:start]}{label[0].upper()} {rest}", label, steps
