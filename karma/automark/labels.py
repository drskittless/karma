"""Word labels before an equals sign: is `Area` in `Area = 100` the name of what this step asks for?

Only a plain name in the scheme (`Area`, `Area of the rectangle`) can be a label. Nothing is guessed from longer or
symbolic descriptions: `Profit %` is not `Profit`. Any other word stays in the line, where the checker cannot read it
and the answer goes to the teacher.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import NamedTuple

from karma.contracts.marking import MarkRequest

_WRAPPER = r"\\(?:text|mathrm|operatorname|textbf|mathbf|textit|mathit|textrm)\s*\{([A-Za-z.\s~]*)\}"
_TEX_SPACE = r"\\[,;: ]|\\q?quad|[\s~]"
_TEX_LABEL = re.compile(rf"(?:{_WRAPPER}|[A-Za-z.]|(?<=[A-Za-z])-(?=[A-Za-z])|{_TEX_SPACE})+")
_TEXT_LABEL = re.compile(r"(?:[A-Za-z.\s]|(?<=[A-Za-z])-(?=[A-Za-z]))+")
_PREFIX = re.compile(r"\\\[|\\therefore(?![A-Za-z])|\\Rightarrow(?![A-Za-z])|[$∴⇒\s]")
_NOTHING = re.compile(r"[\s:.$]*(?:\\\])?[\s$]*")
_BELOW = re.compile(r"[\d(\[√≈+.-]|\\(?:sqrt|[dt]?frac)")          # how a value on the line under a label may start
# a formula is letters and operators only; the few numbers allowed are the usual constants (`2(l + b)`, `22/7`, `PRT/100`)
_TEX_SIGN = re.compile(r"\\(times|cdot|div|pi|[dt]?frac|left|right)(?![A-Za-z])|\\\]")
_CONSTANT = r"22\s*/\s*7(?![\d.])|(?<![\d.])[1-4](?![\d.])|(?<=[/{])\s*100(?![\d.])"
_FORMULA = re.compile(rf"(?:[A-Za-zπ²³½*×·+/÷^(){{}}$.\s-]|{_CONSTANT})+")
_VALUE = re.compile(r"\d\s*(?:[ckm]?m|k?g|s|h|[A-Za-z]{3,})(?![A-Za-z])|[A-Za-zπ)}²³]\s+\d|"
                    r"(?<![A-Za-z])(?:is|not|or|rs|sq|units?|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|[a-z]+teen|"
                    r"(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand)(?![A-Za-z])", re.I)
_UNITS = set("mm cm dm m km mg g kg ml l s h hr hrs yr yrs min ft in ha n u".split())
_FILLER = {"the", "a", "an", "its", "find", "finds", "finding", "calculate", "calculates", "calculating", "compute",
           "computes", "correct", "required"}
_ARTICLE = {"the", "a", "an", "this", "that", "given"}
_PART = {"sum", "difference", "product", "half", "square", "cube", "root", "twice", "double", "increase", "decrease", "change"}
_REQUEST = re.compile(r"\b(?:find|calculate|compute|work out|determine|evaluate|what|how|which|state|write|show|prove|solve|give|also|hence)\b")
_SHORT = {                                  # standard short forms; written in capitals, with or without full stops
    "SI": ("simple interest",), "CI": ("compound interest",), "CP": ("cost price",), "SP": ("selling price",),
    "MP": ("marked price",), "CSA": ("curved surface area",), "LSA": ("lateral surface area",), "TSA": ("total surface area",),
    "HCF": ("highest common factor",), "LCM": ("lowest common multiple", "least common multiple"),
    "GCD": ("greatest common divisor",),
}
_SHORT_WORDS = {"sum", "age", "tax"}        # other words this short could be a product: `lbh`, `PRT`
MAX_LABEL = 80


class Label(NamedTuple):
    steps: frozenset = frozenset()          # ids of the steps this line speaks about
    written: str = ""                       # the label as the student wrote it
    line: str = ""                          # the line with the label as one letter; empty when it cannot be read so
    unclear: bool = False                   # speaks about the step but may state a value nobody can check


def _squeeze(words: str) -> str:            # the reader returns `Areaofrectangle` for `Area of rectangle`
    return re.sub(r"[^a-z]", "", words.lower())


def _plain(text: str) -> tuple[str, str]:
    """(quantity, what it belongs to) from a plain name: `Area of the rectangle` gives (`area`, `rectangle`)."""
    text = text.strip().rstrip(".:").lower()
    if len(text) > MAX_LABEL or not re.fullmatch(r"[a-z\s-]+", text):
        return "", ""
    words = text.replace("-", " ").split()
    while words and words[0] in _FILLER:
        words.pop(0)
    if {"and", "or", "not", "no"} & set(words):
        return "", ""
    at = words.index("of") if "of" in words else len(words)
    return " ".join(words[:at]), " ".join(w for w in words[at + 1:] if w not in _ARTICLE)


def _asked_of(name: str, question: str) -> set[str]:
    """What the question asks this quantity of, only when it asks for one thing: `Find the area of a rectangle ...`."""
    found = list(_REQUEST.finditer(question))
    if len(found) != 1 or question.count("?") > 1:
        return set()
    words = re.findall(r"[a-z]+|[^a-z\s]", question[found[0].end():])[:12]
    while words and words[0] in _FILLER | {"is"}:
        words.pop(0)
    wanted = [*name.split(), "of"]
    if words[:len(wanted)] != wanted:
        return set()
    rest = [w for w in words[len(wanted):] if w not in _ARTICLE][:2]
    return {" ".join(rest[:n]) for n in (1, 2) if len(rest) >= n and all(w.isalpha() and w not in ("not", "no") for w in rest[:n])}


def _names(description: str, question: str) -> set[str]:
    """Labels that name this step: words squeezed to lower case, short forms in capitals."""
    name, thing = _plain(description)
    if name.upper() in _SHORT:
        name = _SHORT[name.upper()][0]
    if not name:
        return set()
    things = {thing} if thing else _asked_of(name, question)
    full = {name}
    if name in ("interest", "simple interest") and not re.search(r"compound|\bc\.?i\b", f"{description.lower()} {question}"):
        kinds = re.sub(r"(?:rate|per ?cent) of interest|interest rate", "", question).count("interest")
        if name == "simple interest" or ("simple interest" in question and kinds == 1):
            full = {"interest", "simple interest"}
    if name == "amount" and thing:          # the amount of tax is not the amount
        full = set()
    elif name in ("amount", "total amount") and "total amount" in question:
        full = {"amount", "total amount"}
    short = {s for s, meanings in _SHORT.items() if full & set(meanings)}
    full |= {f"{n} of {the}{t}" for n in full or {name} for the in ("", "the ") for t in things}
    if thing and name in _PART:             # the sum of squares is not the sum
        full.discard(name)
    words = {_squeeze(w) for w in full}
    return {w for w in words if w in _SHORT_WORDS or (len(w) > 3 and re.search("[aeiou]", w) and w not in "abcdefghijklmnopqrstuvwxyz")} | short


def step_labels(req: MarkRequest) -> dict[str, set[str]]:
    """For each step, the labels that name it. A name two steps share names neither."""
    question = (req.question_text or "")[:20_000].lower()
    names = {s.id: _names(s.description or "", question) for s in req.steps}
    count = Counter(n for found in names.values() for n in found)
    return {step: {n for n in found if count[n] == 1} for step, found in names.items()}


def _is_formula(right: str) -> bool:
    """`l × b`, `2(l + b)` or `PRT/100`: working that states no value. Any doubt means it is not one."""
    if len(right) > 400:
        return False
    text = _TEX_SIGN.sub(lambda m: {"pi": "π", "times": "×", "cdot": "·", "div": "÷"}.get(m[1], ""), re.sub(_WRAPPER, r"\1", right))
    if not _FORMULA.fullmatch(text) or _VALUE.search(text):
        return False
    flat = re.sub(r"\^\s*\{?\s*[23]\s*\}?|[²³]", " ", text)
    if re.search(r"[\dπ½]", flat) and all(w.lower() in _UNITS for w in re.findall("[A-Za-z]+", flat)):
        return False                        # `4π`, `2 hr`
    if re.search(r"[A-Za-zπ)²³]\s*\(?\s*\d", text):
        return False                        # `l × b (4)`
    bare = re.sub(r"[\s$.]", "", text)
    return len(bare) > 1 and (not bare.isalpha() or "π" in bare or not re.search("[aeiou]", bare, re.I)) and bool(re.search("[A-Za-zπ]", bare))


def _mentions(text: str, names: set[str]) -> bool:
    letters = _squeeze(text)
    return any(re.search(r"(?<![A-Za-z])" + r"\.?\s?".join(n) + r"(?![A-Za-z])", text) if n in _SHORT
               else n in letters if len(n) > 3 else re.search(rf"(?i)(?<![a-z]){n}(?![a-z])", text) for n in names)


def read_label(text: str, latex: bool, labels: dict[str, set[str]], above: Label = Label()) -> Label:
    """What this line says about the steps, given the line above it.

    The label becomes its first letter, which is what a student could have written instead, so `Area = 90`, then
    `A = 100` is seen as two values for one thing.
    """
    if not any(labels.values()):
        return Label()
    start = 0
    while m := _PREFIX.match(text, start, start + 40):
        start = m.end()
    body, digits = text[start:], any(ch.isnumeric() for ch in text)
    if above.steps and (body.startswith("=") or (not above.line and not above.unclear and _BELOW.match(body))):
        return Label(above.steps, unclear=not _is_formula(body.removeprefix("=")))               # `= 90` under `Area = l × b`
    m = (_TEX_LABEL if latex else _TEXT_LABEL).match(text, start, start + MAX_LABEL)
    if m:
        label = re.sub(_TEX_SPACE, " ", re.sub(_WRAPPER, r"\1", m[0])).strip()
        short = re.sub(r"[. ]", "", label)
        steps = frozenset(s for s, names in labels.items()
                          if short in names & _SHORT.keys() or ("." not in label and _squeeze(label) in names))
        rest = text[m.end():]
        if steps and _NOTHING.fullmatch(rest):            # a heading, such as `Area` on its own line
            return Label(steps)
        if steps and rest.startswith("=") and not rest.startswith("=="):
            if _is_formula(rest[1:]):
                return Label(steps)
            return Label(steps, label, f"{text[:start]}{label[0].upper()} {rest}", unclear=True)
        if steps:
            return Label(steps, unclear=True)                   # `Area ≠ 100`
    steps = frozenset(s for s, names in labels.items() if digits and _mentions(text[:400], names))
    return Label(steps, unclear=bool(steps))                    # `90 = Area`, `Total area = 90`


def _letter(text: str, raw: str) -> str:
    """The one letter a line gives a value to: `I` in `I = 6200`, `6200 = I` or `2I = 12400`; empty when there is none."""
    for line in (text, raw):
        start = 0
        while m := _PREFIX.match(line, start, start + 40):
            start = m.end()
        if m := re.match(r"([A-Za-z])\s*=", line[start:start + 40]) or re.search(r"=\s*([A-Za-z])[\s$.]{0,9}(?:\\\])?$", line[-20:]):
            return m[1]
    found = set(re.findall("[A-Za-z]", text[:400]))
    return found.pop() if len(found) == 1 else ""


def letter_steps(lines: list[tuple[str, str]], found: list[Label], labels: dict[str, set[str]]) -> list[frozenset]:
    """For each (text, raw) line without a label, the labelled steps its letter stands for; empty when it is free.

    After `Interest = 1200`, `I = 6200` is a second value for the interest and never the amount, whichever comes first.
    """
    letters = {step: {n[0].upper() for n in labels[step]} | {w[0].upper() for w in ("interest", "amount", "area")
                                                             if any(w in n for n in labels[step])}
               for step in frozenset().union(*(f.steps for f in found))}
    out: list[frozenset] = []
    for (text, raw), label in zip(lines, found):
        if label.steps:
            out.append(frozenset())
        elif raw.lstrip("\\[$ ").startswith("="):               # `= 6200` under `I = P + Q`
            out.append(out[-1] if out else frozenset())
        else:
            letter = _letter(text, raw).upper()
            out.append(frozenset(step for step, own in letters.items() if letter in own))
    return out
