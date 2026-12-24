"""Reads an official CBSE English marking scheme from its printed lines (Answer Sheet Tester). Pure.

These schemes are nested: a question (6), often a choice (A/B), often parts (i, ii, iii). The years differ in how they
write it: "6.", "6 .", "( iv )", "iv.", "iv)", "(A)", "a.", "A i)". So each line may only continue the numbering that is
open: the next question, the next choice letter or the next part, near the place where the last one stood. Everything
else belongs to the marking point above it. Nothing is skipped silently: `check` compares the marks found with the
marks printed and names what is missing."""
from __future__ import annotations

import re
from fractions import Fraction

from karma_web.scheme_layout import rows_of

ROMAN = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv"]
_WORDS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_SECTION = re.compile(r"^SECTION\s*[-–—:]?\s*([A-E])\b", re.I)
_QUESTION = re.compile(r"^(\d{1,2})(\s*[.)])?(?:\s*(?=[A-Z(])|\s+|$)(.*)$")
_PART = re.compile(r"^\(?\s*([ivx]{1,5})\s*[.)]\s*(.*)$")
_LETTER = re.compile(r"^(\(?)\s*([A-Ea-e])\s*([.)]?)(?:\s+(.*)|(\(.*)|)$")
_CHOICE_TEXT = re.compile(r"^(?:$|\(?\s*[ivx]{1,5}\s*[.)]|Value\s*P|Suggested|\W*(?:Any|At\s+least|Format|Organi[sz]ation)\b)", re.I)
_FURNITURE = re.compile(r"^\d+/\d+/\d+(?:\s+\d+\s+P\.?T\.?O\.?)?$|^Set\s+\d|^\(?Q\.\s*P\.\s*CODE|^P\s*a\s*g\s*e\b|^P\.?T\.?O", re.I)
_OPTION = re.compile(r"^\(?\s*([A-Da-d])\s*\)\s*[-–—]*\s*(.*)$")


def is_english(scheme: str) -> bool:
    head = " ".join(scheme.split())[:9000]
    return bool(re.search(r"\bENGLISH\b", head, re.I)) and not re.search(r"MATHEMATICS\s*\(", head, re.I)


def _tidy(text: str) -> str:
    text = re.sub(r"\(\s*([A-Za-z]{1,5})\s*\)", r"(\1)", " ".join(text.split()))
    return re.sub(r"^(\d{1,2}|[A-Za-z])\s+\.", r"\1.", text)


def product(text: str) -> tuple[int, int, int] | None:
    """The sum printed for a question, "4 x 3 = 12"; the sign itself is sometimes lost in the PDF."""
    m = re.search(r"(\d{1,2})\s*\W?[xX×]?\W?\s*(\d{1,2})\s*=\s*(\d{1,2})\b", text)
    if m and int(m[1]) * int(m[2]) == int(m[3]):
        return int(m[1]), int(m[2]), int(m[3])
    m = re.search(r"\b(\d{1,2})\s*[xX×]\s*(\d{1,2})\b", text)
    return (int(m[1]), int(m[2]), int(m[1]) * int(m[2])) if m else None


def amount(text: str) -> Fraction | None:
    """Marks of one line of the marks column or in brackets: "1", "½ + ½", "2+1", "(1+1)+1", "2+1=3"."""
    text = text.replace(" ", "").strip()
    if not re.fullmatch(r"[\d½+()=]+", text) or not re.search(r"[\d½]", text):
        return None
    total = Fraction(0)
    for piece in re.findall(r"\d*½|\d+", text.split("=")[0]):
        total += Fraction(piece.replace("½", "") or 0) + (Fraction(1, 2) if "½" in piece else 0)
    return total if 0 < total <= 20 else None


def _marks_of(rows: list[dict]) -> Fraction | None:
    """The marks printed for one part: in the column, or at the end of one of its lines."""
    column = [a for r in rows if (a := amount(r["mark"]))]
    if column:
        return sum(column, Fraction(0))
    for r in rows:
        m = re.search(r"\((\(?[\d½][\d½+=() ]*)\)?\s*\d?$", r["body"]) or re.search(r"\s([\d½]+(?:\s*\+\s*[\d½]+)*)$", r["body"])
        if m and (a := amount(m[1])) and a <= 6:
            return a
    return None


def parse(pieces: list[tuple]) -> list[dict]:
    """[{number, page, section, head: rows, nodes: [{choice, part, page, rows}]}] in printed order."""
    questions: list[dict] = []
    section, started = "", False
    after_or = False
    for r in rows_of(pieces):
        body = _tidy(r["body"])
        found = _SECTION.match(body)
        if found and (started or found[1].upper() == "A"):
            section, started = found[1].upper(), True
            if questions:
                questions[-1].setdefault("closed", True)
            totals = re.search(r"(\d{2})\s*Marks|(\d{2})$", f"{body} {r['mark']}", re.I)
            questions.append({"section": section, "marks": int(totals[1] or totals[2]) if totals else None})
            continue
        if started and questions and "number" not in questions[-1] and questions[-1]["marks"] is None:
            totals = re.search(r"\b(\d{2})\s*Marks\b", body, re.I)     # "(20 Marks)" on the line below the heading
            if totals:
                questions[-1]["marks"] = int(totals[1])
                continue
        if re.fullmatch(r"\d{1,2}", body) and not r["mark"] and (r["x"] > 0.26 or r["y"] > 0.9):
            continue                                            # a page number
        if not started or _FURNITURE.match(body) or not (body or r["mark"]) or re.match(r"P\s*a\s*g\s*e", r["mark"]):
            continue
        if re.fullmatch(r"OR", body, re.I):
            after_or = True
            continue
        q = next((q for q in reversed(questions) if "number" in q), None)
        last = q["number"] if q else 0
        node = q["nodes"][-1] if q and q["nodes"] else None
        m = _QUESTION.match(body)
        if m and r["x"] < 0.26 and int(m[1]) in (last, last + 1) and not re.match(r"marks?\b", m[3], re.I) and (
                m[2] or r["x"] < 0.13) and (node is None or r["x"] <= node["x"] + 0.07) and not re.match(r"[½+x×]", m[3]):
            if int(m[1]) == last + 1:
                questions.append({"number": last + 1, "page": r["page"], "section": section, "head": [{**r, "body": m[3]}], "nodes": []})
                after_or = False
                continue
            if q and not q["nodes"]:                            # "2." printed again above its value points
                q["head"].append({**r, "body": m[3]})
                continue
        if q is None:
            continue
        text, choice, part = body, node["choice"] if node else "", None
        c = _LETTER.match(text)
        if c and (c[1] or c[3] or re.match(r"\(?[ivx]+\s*[.)]|Suggested", c[4] or "")):
            rest = (c[4] or c[5] or "").strip()
            due = chr(ord(choice) + 1) if choice else "a" if not q["nodes"] else ""
            near = not q["nodes"] or r["x"] <= max(n["x"] for n in q["nodes"] if n["choice"] == choice) + (0.09 if re.match(r"Value\s*P", rest, re.I) else 0.03)
            if c[2].lower() == due and near and (after_or or _CHOICE_TEXT.match(rest)):
                choice, text = c[2].lower(), rest
                node = {"choice": choice, "part": "", "page": r["page"], "x": r["x"], "rows": []}
                q["nodes"].append(node)
                after_or = False
        p = _PART.match(text)
        if p and p[1] in ROMAN:
            done = [n for n in q["nodes"] if n["choice"] == choice and n["part"]]
            due, at = len(done), ROMAN.index(p[1])
            shift = r["x"] - min((n["x"] for n in done), default=r["x"])
            same = not done or done[0]["bracket"] == text.startswith("(")      # "ii. date" is a list inside part "(i)"
            if at == due and (shift <= 0.03 or shift <= 0.065 and same or text != body):
                bracket = text.startswith("(")
                part, text = p[1], p[2]
        if part:
            q["nodes"].append({"choice": choice, "part": part, "page": r["page"], "x": r["x"], "bracket": bracket, "rows": [{**r, "body": text}]})
            after_or = False
        elif node is not None:
            node["rows"].append({**r, "body": ("OR " if after_or else "") + text})
            after_or = False
        else:
            q["head"].append({**r, "body": text})
    return questions


def wanted(head: str) -> int | None:
    """How many the student answers: "Answer any four of the following five"."""
    m = re.search(r"\bany\s+(?:f\s+)?(\w+)", head, re.I)
    return (_WORDS.get(m[1].lower()) or (int(m[1]) if m[1].isdigit() else None)) if m else None


def draft(pieces: list[tuple], paper_marks: dict[str, Fraction] | None = None, total: int | None = None) -> tuple[list[dict], dict]:
    """(questions in the form build_questions uses, report). An id names the whole path: "Q6(b)(iii)"."""
    items = parse(pieces)
    sections = [q for q in items if "number" not in q]
    out, problems, worths = [], [], {}
    for q in (q for q in items if "number" in q):
        n, head = q["number"], " ".join(f"{r['body']} {r['mark']}" for r in q["head"])
        nodes = [x for x in q["nodes"] if x["part"] or not any(y["choice"] == x["choice"] and y["part"] for y in q["nodes"])]
        any_n, sum_ = wanted(head), product(head)
        first = f"{q['head'][0]['body']} {q['head'][0]['mark']}".strip()
        worth = Fraction(sum_[2]) if sum_ else None
        if worth is None:
            m = (re.search(r"\b(\d{1,2})\s*marks\b", first, re.I) or re.search(r"(?:^|[\s:])(\d{1,2})$", first)
                 or re.search(r"\b(\d{1,2})\s*marks\b", head, re.I))
            worth = Fraction(m[1]) if m and int(m[1]) <= 20 else (paper_marks or {}).get(f"Q{n}")
        letters = list(dict.fromkeys(x["choice"] for x in nodes))
        parts = [x for x in nodes if x["part"]]
        given = {id(x): _marks_of(x["rows"]) for x in nodes}
        whole = not parts or letters == [""]                    # the nodes themselves are what "any four" counts
        values = {v for v in given.values() if v}
        count = any_n if len(nodes) > 1 and any_n and any_n <= len(nodes) else None
        each = None
        if sum_ and len(nodes) > 1 and whole:
            if len(values) == 1 and all(given.values()) and worth / next(iter(values)) in sum_[:2]:
                count = int(worth / next(iter(values)))         # each part's own marks agree with the sum
            elif count not in sum_[:2]:
                count = max((f for f in sum_[:2] if f <= len(nodes)), default=None)
            each = worth / count if count else None
        elif worth and len(nodes) > 1 and whole and (not values or letters != [""] and not count):
            each = worth if letters != [""] and not count else worth / (count or len(nodes))      # (a) or (b)
        elif count and len(values) == 1 and all(given.values()):
            each = next(iter(values))
        elif sum_ and not values and not whole:                 # "1 x 5 = 5" for every choice of extracts
            each = Fraction(min(sum_[:2]))
        if not parts and letters not in ([], [""]) and worth and not each:
            each = worth                                        # (a) OR (b), each worth the whole question
        for x in nodes:
            given[id(x)] = each or given[id(x)] or (worth if len(nodes) == 1 else None)
        if parts and letters != [""]:
            sums = {c: sum((given[id(x)] or 0 for x in parts if x["choice"] == c), Fraction(0)) for c in letters}
            worth = worth or next(iter(sums.values()))
            for c, s in sums.items():
                if s != worth:
                    problems.append(f"Q{n}({c}): the marks of its parts add up to {s}, but the question is worth {worth}")
        elif parts:
            s = (count or len(parts)) * each if each else sum((given[id(x)] or 0 for x in parts), Fraction(0))
            worth = worth or s
            if s != worth:
                problems.append(f"Q{n}: the marks of its parts add up to {s}, but the question is worth {worth}")
        offered = re.search(r"\bfollowing\s+(\w+)|\bof\s+the\s+(\w+)\s+questions", head, re.I)
        offered = _WORDS.get((offered[1] or offered[2] or "").lower()) if offered else None
        if not (parts and letters != [""]) and len(nodes) < max(any_n or 0, offered or 0):
            problems.append(f"Q{n}: only {len(nodes)} of its {max(any_n or 0, offered or 0)} parts were found")
        if not worth:
            problems.append(f"Q{n}: its marks were not found")
        worths[n] = worth
        rule = re.sub(r"\s+", " ", head)[:300]
        for x in nodes or [{"choice": "", "part": "", "page": q["page"], "rows": q["head"]}]:
            text = " ".join(r["body"] for r in x["rows"] if r["body"]).strip()
            qid = f"Q{n}" + (f"({x['choice']})" if x["choice"] else "") + (f"({x['part']})" if x["part"] else "")
            marks = given.get(id(x)) or worth
            option = _OPTION.match(text)
            if not text:
                problems.append(f"{qid}: no marking points were found")
            out.append({"id": qid, "marks": marks, "page": x["page"], "rule": rule if nodes else "",
                        "options": [{"steps": [{"description": text, "marks": marks or Fraction(0),
                                                "check_result": option[1].upper() if option else ""}]}]})
    return out, _report(pieces, sections, worths, problems, out, total)


def _report(pieces, sections, worths, problems, out, total=None) -> dict:
    numbers = sorted(worths)
    found = sum((w for w in worths.values() if w), Fraction(0))
    printed = sum(s["marks"] for s in sections) if sections and all(s["marks"] for s in sections) else total
    if printed and printed != found:
        problems.append(f"The paper is worth {printed} marks, but the questions found add up to {found}: some may be missing")
    return {"questions": len(numbers), "parts": len(out), "numbers": numbers, "marks": str(found), "printed_marks": printed,
            "pages": sorted({p[0] for p in pieces}), "problems": problems}
