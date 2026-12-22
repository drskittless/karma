"""Marking-scheme documents (JSON) <-> karma.marking.scheme.Scheme, and draft pre-fill from the scheme PDF.

Document shape:
{"set_id": "...", "version": "v1", "tick": "1/2", "source": "...",
 "questions": [{"id": "Q21", "section": "B", "title": "...", "choice_rule": "refer",
                "options": [{"id": "A", "steps": [{"id": "A1", "ticks": 1, "description": "...",
                             "prerequisites": [], "carry_forward": false, "check_result": "", "check_method": ""}]}]}]}
`section` and `title` are display metadata; everything else maps 1:1 onto the core dataclasses, whose
validation (choice rules, equal option maxima, known prerequisites) is reused, not repeated.
"""
from __future__ import annotations

import re
from dataclasses import asdict
from fractions import Fraction

from karma.marking.scheme import ChoiceRule, Option, Question, Scheme, SchemeError, Status, Step


def to_core(doc: dict, author: str) -> Scheme:
    try:
        tick = Fraction(str(doc["tick"]))
        if tick <= 0:
            raise SchemeError("tick must be positive")
        questions = tuple(
            Question(q["id"], tuple(
                Option(o["id"], tuple(
                    Step(s["id"], int(s["ticks"]), s.get("description", ""), tuple(s.get("prerequisites", ())),
                         bool(s.get("carry_forward", False)), s.get("check_result", ""), s.get("check_method", ""))
                    for s in o["steps"]))
                for o in q["options"]),
                ChoiceRule(q.get("choice_rule", "single")))
            for q in doc["questions"])
    except (KeyError, TypeError, ValueError) as e:
        raise SchemeError(f"malformed scheme document: {e}") from e
    ids = [q.id for q in questions]
    if len(ids) != len(set(ids)):
        raise SchemeError("question IDs must be unique")
    return Scheme(doc["set_id"], doc["version"], tick, questions, author=author, source=doc.get("source", ""))


def from_core(s: Scheme, meta: dict[str, dict] | None = None) -> dict:
    meta = meta or {}
    return {"set_id": s.set_id, "version": s.version, "tick": str(s.tick), "source": s.source,
            "questions": [{"id": q.id, "section": meta.get(q.id, {}).get("section", ""),
                           "title": meta.get(q.id, {}).get("title", ""), "choice_rule": q.choice_rule.value,
                           "options": [{"id": o.id, "steps": [
                               {**asdict(st), "prerequisites": list(st.prerequisites)} for st in o.steps]}
                               for o in q.options]}
                          for q in s.questions]}


def load(row_doc: dict, author: str, status: str, reviewer: str | None, signer: str | None,
         fingerprint: str | None = None) -> Scheme:
    """Rebuild a stored scheme through the core lifecycle, so review/sign rules are re-checked on every load."""
    s = to_core(row_doc, author)
    if status == Status.SIGNED.value and s.fingerprint != fingerprint:
        raise SchemeError("signed scheme fingerprint is missing or does not match its document")
    if status == Status.SIGNED.value and reviewer and reviewer == signer:
        s.activate(signer)                                   # single admin activation (D27)
        return s
    if status in (Status.REVIEWED.value, Status.SIGNED.value):
        s.review(reviewer or "")
    if status == Status.SIGNED.value:
        s.sign(signer or "")
    return s


def incomplete(doc: dict) -> list[str]:
    """Reasons a draft cannot go to review: every step needs a positive mark and a description."""
    out = []
    for q in doc.get("questions", []):
        if not q.get("options"):
            out.append(f"{q.get('id')}: no options")
        for o in q.get("options", []):
            if not o.get("steps"):
                out.append(f"{q.get('id')}/{o.get('id')}: no steps")
            for s in o.get("steps", []):
                if int(s.get("ticks", 0)) <= 0:
                    out.append(f"{q.get('id')}/{o.get('id')}/{s.get('id')}: marks not set")
                if not str(s.get("description", "")).strip():
                    out.append(f"{q.get('id')}/{o.get('id')}/{s.get('id')}: description missing")
            total = parse_marks(q.get("marks"))
            if total and o.get("steps"):
                try:
                    got = sum(int(s.get("ticks", 0) or 0) for s in o["steps"]) * Fraction(str(doc.get("tick", "1/2")))
                except (ValueError, ZeroDivisionError):
                    continue
                if got != total:
                    out.append(f"{q.get('id')}/{o.get('id')}: steps add up to {_fmt(got)}, question is worth {_fmt(total)}")
    return out


_QSTART = re.compile(r"^\s*(?:Q(?:uestion)?\.?\s*)?(\d{1,2})\s*[.)]\s*(.*)$")
_SECTION = re.compile(r"^\s*SECTION\s+[A-E]\b", re.I)
_EACH = re.compile(r"(\d+)\s*marks?\s+each", re.I)
_OPT = re.compile(r"^\s*\(([a-d])\)\s*$", re.I)
_MARK_TOKEN = r"(?:\d+\s*½|\d+\.\d+|\d+/\d+|\d+|½|¼|¾)"
_MARK_LINE = re.compile(rf"^\s*{_MARK_TOKEN}(?:\s*\+\s*{_MARK_TOKEN})*\s*$")


def parse_marks(x) -> Fraction | None:
    """'2', '1.5', '1/2', '½', '1½', '½ + ½' -> Fraction; None if empty or unreadable."""
    s = str(x if x is not None else "").strip()
    if not s:
        return None
    total = Fraction(0)
    for tok in s.split("+"):
        tok = tok.strip().replace("½", " 1/2").replace("¼", " 1/4").replace("¾", " 3/4").strip()
        try:
            total += sum((Fraction(p) for p in tok.split()), Fraction(0))
        except (ValueError, ZeroDivisionError):
            return None
    return total


def _fmt(f: Fraction) -> str:
    return str(f.numerator) if f.denominator == 1 else f"{float(f):g}"


def _steps(lines: list[str], marks: Fraction | None, tick: Fraction) -> tuple[list[dict], str]:
    """Steps of one option. Step marks are the ones printed in the key (the last mark lines that add up to the
    question's marks); if they cannot be read, the question's marks are split equally (one step per mark)."""
    cands = [(i, parse_marks(ln)) for i, ln in enumerate(lines) if _MARK_LINE.match(ln)]
    cands = [(i, v) for i, v in cands if v and marks and v <= marks]
    step_marks: list[Fraction] = []
    origin = ""
    if marks:
        origin = "answer key"
        acc = Fraction(0)
        for _, v in reversed(cands):                         # shortest run at the end that sums to the marks
            acc += v
            step_marks.insert(0, v)
            if acc >= marks:
                break
        if acc != marks:
            n = max(1, int(marks))
            step_marks = [marks / n] * n
            origin = "split equally"
    mark_rows = {i for i, _ in cands}
    text = [ln for i, ln in enumerate(lines) if i not in mark_rows and ln.strip() and ln.strip().upper() != "OR"]
    n = max(1, len(step_marks))
    chunks = [text[k * len(text) // n:(k + 1) * len(text) // n] for k in range(n)]
    out = []
    for k in range(n):
        v = step_marks[k] if step_marks else None
        ticks = int(v / tick) if v is not None and (v / tick).denominator == 1 else 0
        out.append({"id": f"S{k + 1}", "ticks": ticks, "description": (" ".join(chunks[k]) or "see answer key")[:500],
                    "prerequisites": [], "carry_forward": False, "check_result": "", "check_method": ""})
    return out, origin


_SEP = re.compile(r"^\s*[-_=–—]{10,}\s*$")
_RIGHT_MARK = re.compile(rf"(?:^\s{{20,}}|\S\s{{4,}})({_MARK_TOKEN}(?:\s*\+\s*{_MARK_TOKEN})*)\s*$")
_ANSWER_START = re.compile(r"^\s*(?:Answer\s*[:(]|Solution\b|Sol\.|Ans\.)", re.I)


_GRAPHIC_MARK = re.compile(r"\S {20,}$")                    # content, then the blank where a mark graphic was
_OPT_B = re.compile(r"^\s*(?:(?:Answer|Solution|Sol\.|Ans\.)\s*:?\s*)?\(b\)", re.I)


def _step(n: int, ticks: int, text: list[str]) -> dict:
    return {"id": f"S{n}", "ticks": ticks, "description": (" ".join(x for x in text if x) or "see answer key")[:500],
            "prerequisites": [], "carry_forward": False, "check_result": "", "check_method": ""}


def _key_lines(raw: list[str], first: int) -> list[str]:
    """Answer-key lines from `first`, without page headers/footers and their page numbers."""
    lines, skip_next = [], False
    for ln in raw[first:]:
        if re.search(r"P\.T\.O|^\s*\d{2,3}/\d+/\d+\b", ln):        # page header/footer, then its page number
            skip_next = not re.search(r"\d\s+P\.T\.O", ln)
            continue
        if skip_next and re.match(r"^\s*\d{1,2}\s*$", ln):
            skip_next = False
            continue
        skip_next = False
        lines.append(ln)
    return lines


def _marked_steps(block: list[str], tick: Fraction, graphic_marks: bool = False) -> tuple[list[dict], Fraction, bool]:
    """Steps of one option: a step ends at a mark at the far right of a line. With graphic_marks, a line that ends in
    a long blank (where a ½ graphic was) also ends a step, with its mark unknown (0 ticks). Returns the steps, the
    total of the marks read, and whether every step's mark was read."""
    out, text_acc, total, all_read = [], [], Fraction(0), True
    for ln in block:
        m = _RIGHT_MARK.search(ln)
        v = parse_marks(m.group(1)) if m else None
        if v and v <= 5:
            text_acc.append(ln[:m.start(1)].strip())
            ticks = int(v / tick) if (v / tick).denominator == 1 else 0
            out.append(_step(len(out) + 1, ticks, text_acc))
            text_acc, total = [], total + v
        elif ln.strip() and ln.strip().upper() != "OR":
            text_acc.append(ln.strip())
            if graphic_marks and _GRAPHIC_MARK.search(ln.rstrip("\n")) and len(re.sub(r"[^\w=]", "", ln)) >= 2:
                out.append(_step(len(out) + 1, 0, text_acc))
                text_acc, all_read = [], False
    if not out:
        return [_step(1, 0, text_acc)], total, False
    if text_acc:                                             # trailing working after the last mark
        out[-1]["description"] = (out[-1]["description"] + " " + " ".join(text_acc))[:500]
    return out, total, all_read


def _fit_steps(steps: list[dict], marks: Fraction, tick: Fraction) -> tuple[list[dict], str]:
    """Give a question's marks to the key's own steps (D35). Marks read from the key are kept when they leave a
    share for the unread steps; otherwise every step gets an equal share. A step never gets less than one tick:
    extra steps are merged into the last one."""
    n_ticks = int(marks / tick)
    if len(steps) > n_ticks:
        rest = steps[n_ticks - 1:]
        steps = steps[:n_ticks - 1] + [{**rest[0], "ticks": 0,
                                        "description": " ".join(x["description"] for x in rest)[:500]}]
        for k, st in enumerate(steps):
            st["id"] = f"S{k + 1}"
    read = sum(int(x["ticks"]) for x in steps)
    zeros = [x for x in steps if int(x["ticks"]) == 0]
    if read == n_ticks and int(steps[0]["ticks"]) > 0:      # printed marks add up: unmarked lines are working
        kept: list[dict] = []
        for x in steps:
            if int(x["ticks"]) == 0:
                kept[-1]["description"] = (kept[-1]["description"] + " " + x["description"])[:500]
            else:
                kept.append(x)
        for k, st in enumerate(kept):
            st["id"] = f"S{k + 1}"
        return kept, "answer key"
    if not (zeros and n_ticks - read >= len(zeros)):         # key marks unusable: equal shares for every step
        for x in steps:
            x["ticks"] = 0
        zeros, read = steps, 0
    base, extra = divmod(n_ticks - read, len(zeros))
    for k, x in enumerate(zeros):
        x["ticks"] = base + (1 if k < extra else 0)
    return steps, "split equally"


def _answers_draft(text: str, tick: Fraction) -> list[dict]:
    """Keys without printed question numbers, read by answers (D35): each 'Answer (..)' / 'Solution' line starts
    the next question. Inside one answer, "OR" followed by "(b)" starts option B; an "OR" before a new answer is
    option B only when that answer starts with "(b)" (stray "OR" lines between answers are ignored). Questions are
    numbered in order; the caller checks the count against the question paper."""
    raw = text.splitlines()
    first = next((i for i, ln in enumerate(raw) if _ANSWER_START.match(ln)), None)
    if first is None:
        return []
    qs: list[list[list[str]]] = []                           # question -> options -> lines
    pending_or = False
    for ln in _key_lines(raw, first):
        t = ln.strip()
        if _SEP.match(ln):
            continue
        if t.upper() == "OR":
            pending_or = True
            continue
        if _ANSWER_START.match(ln):
            if pending_or and qs and _OPT_B.match(ln):
                qs[-1].append([ln])
            else:
                qs.append([[ln]])
            pending_or = False
            continue
        if not qs:
            continue
        if pending_or and t:
            if _OPT_B.match(ln):
                qs[-1].append([])
            pending_or = False
        qs[-1][-1].append(ln)
    out = []
    for n, opts in enumerate(qs, 1):
        built = [_marked_steps(o, tick, graphic_marks=True) for o in opts]
        total = built[0][1] if all(b[2] for b in built) else Fraction(0)
        title = " ".join(x.strip() for x in opts[0] if x.strip())[:80]
        out.append({"id": f"Q{n}", "section": "", "title": title, "marks": _fmt(total) if total else "",
                    "marks_from": "answer key" if total else "", "choice_rule": "refer" if len(opts) > 1 else "single",
                    "options": [{"id": chr(65 + k), "steps": b[0]} for k, b in enumerate(built)]})
    return out


def _blocks_draft(text: str, tick: Fraction) -> list[dict]:
    """Keys without printed question numbers (e.g. 430/4/3): one question per block between dashed lines, in
    order; a block starting with "OR" is option B of the previous question. Step marks are the marks at the far
    right of a line (or alone, far right); the question's marks are their total. Unreadable blocks stay at 0."""
    raw = text.splitlines()
    first = next((i for i, ln in enumerate(raw) if _ANSWER_START.match(ln)), None)
    if first is None or sum(1 for ln in raw if _SEP.match(ln)) < 5:
        return []
    lines = _key_lines(raw, first)
    blocks, cur = [], []
    for ln in lines + ["-" * 20]:
        if _SEP.match(ln):
            if any(x.strip() for x in cur):
                blocks.append(cur)
            cur = []
        else:
            cur.append(ln)

    qs: list[dict] = []
    for b in blocks:
        parts, part = [], []
        for ln in b:                                         # "OR" inside a block also separates the options
            if ln.strip().upper() == "OR":
                parts.append(part); part = []
            else:
                part.append(ln)
        parts.append(part)
        parts = [x for x in parts if any(y.strip() for y in x)]
        if not parts:
            continue
        starts_with_or = next((ln.strip().upper() for ln in b if ln.strip()), "") == "OR"
        for k, part in enumerate(parts):
            st, total, _ = _marked_steps(part, tick)
            if qs and (k > 0 or starts_with_or):
                q = qs[-1]
                q["options"].append({"id": chr(65 + len(q["options"])), "steps": st})
                q["choice_rule"] = "refer"
            else:
                title = " ".join(x.strip() for x in part if x.strip())[:80]
                qs.append({"id": f"Q{len(qs) + 1}", "section": "", "title": title,
                           "marks": _fmt(total) if total else "", "marks_from": "answer key" if total else "",
                           "choice_rule": "single", "options": [{"id": "A", "steps": st}]})
    return qs


def paper_marks(text: str) -> dict[str, Fraction]:
    """Marks per question from the question paper's instructions (D33): 'Section B, Questions no. 21 to 25 ...'
    and 'SECTION B ... questions of 2 marks each'. A section runs to the start of the next one; the first section
    starts at question 1. Empty when the paper does not state them."""
    starts: dict[str, tuple[int, int]] = {}
    for m in re.finditer(r"Section\s+([A-E])\s*,?\s*Questions?\s*(?:no\.?|nos\.?|numbers?)?\s*(\d{1,2})\s*(?:to|-|–)\s*(\d{1,2})",
                         text, re.I):
        starts.setdefault(m.group(1).upper(), (int(m.group(2)), int(m.group(3))))
    marks: dict[str, int] = {}
    for m in re.finditer(r"SECTION\s+([A-E])\b(.{0,300}?)\bof\s+(\d)\s*marks?", text, re.S):
        marks.setdefault(m.group(1).upper(), int(m.group(3)))
    secs = sorted(marks)
    if not secs:
        return {}
    begin = {s: (starts[s][0] if s in starts else None) for s in secs}
    if begin[secs[0]] is None:
        begin[secs[0]] = 1
    out: dict[str, Fraction] = {}
    for k, s in enumerate(secs):
        if begin[s] is None:
            return {}
        end = (begin[secs[k + 1]] - 1) if k + 1 < len(secs) and begin[secs[k + 1]] else starts.get(s, (0, 0))[1]
        for qn in range(begin[s], end + 1):
            out[f"Q{qn}"] = Fraction(marks[s])
    return out


def _equal_question(qid: str, marks: Fraction, tick: Fraction) -> dict:
    n = max(1, int(marks)) if marks.denominator == 1 else 1
    each = marks / n
    ticks = int(each / tick) if (each / tick).denominator == 1 else 0
    return {"id": qid, "section": "", "title": "", "marks": _fmt(marks), "marks_from": "split equally",
            "choice_rule": "single", "options": [{"id": "A", "steps": [
                {"id": f"S{k + 1}", "ticks": ticks, "description": "see answer key", "prerequisites": [],
                 "carry_forward": False, "check_result": "", "check_method": ""} for k in range(n)]}]}


def _with_paper(questions: list[dict], pm: dict[str, Fraction], numbered: bool, tick: Fraction) -> list[dict]:
    """Use the paper's question list and marks. Numbered keys: match by ID. Unnumbered keys: the key's blocks are
    used in order only while each block's marks equal the paper's; after the first disagreement the rest are
    split equally, because the order can no longer be trusted."""
    out, aligned = [], True
    by_id = {q["id"]: q for q in questions}
    for k, (qid, marks) in enumerate(sorted(pm.items(), key=lambda x: int(x[0][1:]))):
        q = by_id.get(qid) if numbered else (questions[k] if aligned and k < len(questions) else None)
        ok = q is not None and all(sum(int(s["ticks"]) for s in o["steps"]) * tick == marks
                                   and all(int(s["ticks"]) > 0 for s in o["steps"]) for o in q["options"])
        if ok:
            out.append({**q, "id": qid, "marks": _fmt(marks)})
            continue
        if not numbered:
            aligned = False
        if q is not None and numbered and (marks / tick).denominator == 1:   # keep the key's steps (D35)
            fitted = [(o["id"], *_fit_steps(o["steps"], marks, tick)) for o in q["options"]]
            out.append({**q, "id": qid, "marks": _fmt(marks),
                        "marks_from": " / ".join(sorted({f[2] for f in fitted})),
                        "options": [{"id": oid, "steps": st} for oid, st, _ in fitted]})
        else:
            out.append(_equal_question(qid, marks, tick))
    return out


_MCQ = re.compile(r"^\s*(?:Answer|Ans\.?|Sol\.?|Solution)\s*[:.]?\s*\(([A-D])\)", re.I)
_FINAL = re.compile(r"=\s*(-?\d+(?:\.\d+)?)\s*$")


def add_checks(questions: list[dict]) -> list[dict]:
    """Automatic check values from the key text (D34): an MCQ's correct option ('Answer (C) ...' -> choice C) and,
    for the last step of a written answer, a final '= number'. Empty steps stay for the teacher."""
    for q in questions:
        for o in q.get("options", []):
            steps = o.get("steps", [])
            if not steps:
                continue
            m = _MCQ.match(steps[0].get("description", ""))
            if m and len(steps) == 1:
                steps[0]["check_result"], steps[0]["check_method"] = m.group(1).upper(), "choice"
                continue
            last = steps[-1]
            f = _FINAL.search(last.get("description", "").strip())
            if f and not last.get("check_result"):
                last["check_result"] = f.group(1)
    return questions


def draft_from_text(text: str, set_id: str, version: str = "v1", paper_text: str = "") -> dict:
    """Pre-fill a draft from the answer key's text layer (D32). Questions start at 'SECTION A' (the general
    instructions before it are skipped); a question's marks come from its section header ('... of 2 marks each');
    'OR' followed by the same number starts option B. Step marks are those printed in the key when they add up,
    otherwise the question's marks are split equally. The admin checks and corrects everything before activation."""
    tick = Fraction(1, 2)
    raw = text.splitlines()
    first = next((i for i, ln in enumerate(raw) if _SECTION.match(ln)), 0)
    qs: list[dict] = []
    marks: Fraction | None = None
    last = 0
    cur: dict | None = None
    for ln in raw[first:]:
        m_each = _EACH.search(ln)
        if _SECTION.match(ln) or m_each:
            if m_each:
                marks = Fraction(int(m_each.group(1)))
            continue
        m = _QSTART.match(ln)
        bare = re.match(r"^\s*(\d{1,2})\s*$", ln)                 # "20" printed without its dot
        if bare and int(bare.group(1)) == last + 1 and int(bare.group(1)) > 5:
            m = re.match(r"^\s*(\d{1,2})()", ln)
        elif m and (_MARK_LINE.match(ln) or (last and not last <= int(m.group(1)) <= last + 2) or int(m.group(1)) > 60):
            m = None
        if m:
            n = int(m.group(1))
            if n == last and cur is not None:                # same number again after "OR": option B
                cur["options"].append({"id": chr(65 + len(cur["options"])), "lines": []})
            else:
                cur = {"id": f"Q{n}", "marks": marks, "options": [{"id": "A", "lines": []}]}
                qs.append(cur)
                last = n
            if m.group(2).strip():
                cur["options"][-1]["lines"].append(m.group(2).strip())
            continue
        if cur is not None and not _OPT.match(ln):
            cur["options"][-1]["lines"].append(ln.strip())
    questions = []
    for q in qs:
        opts = [o for o in q["options"] if any(x.strip() for x in o["lines"])] or q["options"][:1]
        title = " ".join(x for x in opts[0]["lines"] if x.strip() and not _MARK_LINE.match(x))[:80]
        built = [(o["id"], *_steps(o["lines"], q["marks"], tick)) for o in opts]
        origins = sorted({x[2] for x in built if x[2]})
        questions.append({"id": q["id"], "section": "", "title": title, "marks": _fmt(q["marks"]) if q["marks"] else "",
                          "marks_from": " / ".join(origins), "choice_rule": "refer" if len(opts) > 1 else "single",
                          "options": [{"id": oid, "steps": st} for oid, st, _ in built]})
    numbered = True
    pm = paper_marks(paper_text) if paper_text else {}
    english = english_draft(text, tick)
    if english and sum(1 for q in english if q["marks"]) > sum(1 for q in questions if q["marks"]):   # D36
        add_checks(english)
        return {"set_id": set_id, "version": version, "tick": "1/2", "source": "uploaded marking scheme PDF",
                "questions": english}
    if len(questions) < 5:                                   # no printed question numbers
        answers = _answers_draft(text, tick)
        if pm and len(answers) == len(pm):                   # one answer per paper question: order is trusted (D35)
            questions = answers
        else:                                                # read by blocks, trusted only while marks agree
            blocks = _blocks_draft(text, tick)
            if len(blocks) > len(questions):
                questions, numbered = blocks, False
    if pm:
        questions = _with_paper(questions, pm, numbered, tick)
    add_checks(questions)
    return {"set_id": set_id, "version": version, "tick": "1/2", "source": "uploaded marking scheme PDF",
            "questions": questions}


def split_marks(doc: dict, force: bool = False) -> dict:
    """Give each question's marks to its steps: steps without marks share what is left equally (force: all steps
    are re-split equally). Questions without marks, or marks that are not whole ticks, are left alone."""
    try:
        tick = Fraction(str(doc.get("tick", "1/2")))
    except (ValueError, ZeroDivisionError):
        return doc
    for q in doc.get("questions", []):
        total = parse_marks(q.get("marks"))
        if not total or (total / tick).denominator != 1:
            continue
        for o in q.get("options", []):
            steps = o.get("steps", [])
            if force:
                for s in steps:
                    s["ticks"] = 0
            zero = [s for s in steps if int(s.get("ticks", 0) or 0) <= 0]
            left = int(total / tick) - sum(int(s.get("ticks", 0) or 0) for s in steps)
            if not zero or left <= 0:
                continue
            base, extra = divmod(left, len(zero))
            for k, s in enumerate(zero):
                s["ticks"] = base + (1 if k < extra else 0)
    return doc


# ---- D36: keys laid out as numbered questions with (i), (ii) parts and "(½ mark)" / rubric lines (e.g. English) ----
_EN_Q = re.compile(r"^\s*(\d{1,2})\s*\.\s*(\S.*)$")
_EN_SUB = re.compile(r"^\s*\(\s*(i{1,3}|iv|v|vi{1,3}|ix|x)\s*\)\s*(.*)$", re.I)
_EN_SECTION = re.compile(r"^\s*Section\s*[-–—:]?\s*([A-E])\b", re.I)
_EN_AXB = re.compile(r"(\d+)\s*[x×X]\s*(\d+)\s*=\s*(\d+)")
_EN_TRAIL = re.compile(r"\S\s{2,}(\d{1,2})\s*$")
_EN_HALF = re.compile(rf"\(\s*({_MARK_TOKEN})\s*marks?\s*\)?\s*$", re.I)
_EN_FOR = re.compile(rf"\(\s*({_MARK_TOKEN})\s*marks?\s+for\s+(?:the\s+)?(.+?)\s*\)", re.I)
_EN_RUBRIC = re.compile(rf"^\s*[-•]?\s*([A-Z][A-Za-z ]{{2,24}}?)\s*[:\-–]+\s*({_MARK_TOKEN})\s*Marks?\b", re.I)
_EN_NOT_RUBRIC = {"marking", "word limit", "marks", "total", "objective", "objectives", "note"}
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
_EN_ANY = re.compile(r"\bany\s+(one|two|three|four|five|six|seven|eight|\d)\b", re.I)


def _rubric(lines: list[str]) -> list[tuple[str, Fraction]]:
    """Mark lines of a question or part: 'Content: 2 Marks', '(½ mark for identification of the error)'."""
    out = []
    for ln in lines:
        m = _EN_FOR.search(ln)
        if m and parse_marks(m.group(1)):
            out.append((m.group(2).strip(), parse_marks(m.group(1))))
            continue
        m = _EN_RUBRIC.match(ln)
        if m and m.group(1).strip().lower() not in _EN_NOT_RUBRIC and parse_marks(m.group(2)):
            out.append((m.group(1).strip(), parse_marks(m.group(2))))
    return out


def _part_steps(lines: list[str], marks: Fraction, generic: list[tuple[str, Fraction]], tick: Fraction,
                prefix: str = "") -> tuple[list[dict], str]:
    """Steps of one part: its own '(½ mark)' lines, else its own rubric, else the question's rubric, else one
    step for the whole part. Marks that do not fit the part are re-split equally (_fit_steps)."""
    text = [x.strip() for x in lines if x.strip()]
    answer = " ".join(text)
    own = []
    for ln in text:
        m = _EN_HALF.search(ln)
        if m and parse_marks(m.group(1)) and not _EN_FOR.search(ln):
            own.append((ln[:m.start()].strip(" -"), parse_marks(m.group(1))))
    rub = own or _rubric(text) or generic
    if rub:
        steps = [_step(k + 1, int(v / tick) if (v / tick).denominator == 1 else 0,
                       [f"{prefix}{label}" + ("" if own else f" — {answer}")]) for k, (label, v) in enumerate(rub)]
    else:
        steps = [_step(1, 0, [prefix + answer])]
    if (marks / tick).denominator != 1 or marks <= 0:
        return steps, "answer key"
    return _fit_steps(steps, marks, tick)


def english_draft(text: str, tick: Fraction) -> list[dict]:
    """Numbered questions with (i), (ii) parts (D36). Question marks from 'a x b = c' or a trailing number; parts
    worth b each. 'any k' of the parts: each part is its own question (Q1(i) ...) in group Q1 with pick k; 'any
    one from (i) and (ii)': OR options; all parts required: one question with each part's steps. The general
    instructions before the first 'Section A' (after 'MARKING SCHEME' when printed) are skipped."""
    raw = text.splitlines()
    base = max((i for i, ln in enumerate(raw) if re.search(r"MARKING\s+SCHEME", ln, re.I)), default=0)
    first = next((i for i in range(base, len(raw)) if _EN_SECTION.match(raw[i])), None)
    if first is None:
        return []
    lines = [ln for ln in raw[first:] if ln.strip() and not re.match(r"^\s*P\s*a\s*g\s*e\s*\|", ln)
             and not re.match(r"^\s*\*{3,}\s*$", ln)]
    qs: list[dict] = []                                      # {n, section, head: [...], parts: [(label, [...])]}
    section, last = "", 0
    for ln in lines:
        s = _EN_SECTION.match(ln)
        if s:
            section = s.group(1).upper()
            continue
        m = _EN_Q.match(ln)
        if m and int(m.group(1)) == last + 1:
            last = int(m.group(1))
            qs.append({"n": last, "section": section, "head": [m.group(2)], "parts": []})
            continue
        if not qs:
            continue
        p = _EN_SUB.match(ln)
        if p:
            qs[-1]["parts"].append((p.group(1).lower(), [p.group(2)]))
        elif qs[-1]["parts"]:
            qs[-1]["parts"][-1][1].append(ln)
        else:
            qs[-1]["head"].append(ln)
    if len(qs) < 2:
        return []
    out = []
    for q in qs:
        head = " ".join(q["head"])
        axb = _EN_AXB.search(head)
        trail = next((_EN_TRAIL.search(x) for x in q["head"][:3] if _EN_TRAIL.search(x)), None)
        total = Fraction(int(axb.group(3))) if axb else Fraction(int(trail.group(1))) if trail else None
        anym = _EN_ANY.search(head)
        pick = (_WORDS.get(anym.group(1).lower()) or int(anym.group(1))) if anym else None
        counted = pick if pick and pick > 1 else len(q["parts"])   # 'a x b = c' is printed both ways round
        each = total / counted if total and counted else None
        generic = _rubric(q["head"])
        qid, parts = f"Q{q['n']}", q["parts"]
        title = re.sub(r"\s+", " ", q["head"][0])[:80]
        base_q = {"section": q["section"], "title": title}
        if parts and pick == 1 and total:                    # "attempt any one from (i) and (ii)": OR options
            built = [_part_steps(body, total, generic, tick) for _, body in parts]
            out.append({**base_q, "id": qid, "marks": _fmt(total), "marks_from": " / ".join(sorted({b[1] for b in built})),
                        "choice_rule": "refer", "options": [{"id": chr(65 + k), "steps": b[0]} for k, b in enumerate(built)]})
        elif parts and pick and pick < len(parts):           # "any five of the six": one question per part
            per = each or (total / pick if total else None)
            for label, body in parts:
                st, how = _part_steps(body, per or Fraction(0), generic, tick)
                out.append({**base_q, "id": f"{qid}({label})", "title": re.sub(r"\s+", " ", body[0])[:80],
                            "marks": _fmt(per) if per else "", "marks_from": how if per else "",
                            "group": qid, "pick": pick, "choice_rule": "single", "options": [{"id": "A", "steps": st}]})
        elif parts:                                          # every part answered: one question, steps per part
            per = each or (total / len(parts) if total else Fraction(0))
            steps, hows = [], set()
            for label, body in parts:
                st, how = _part_steps(body, per, generic, tick, prefix=f"({label}) ")
                steps += st
                hows.add(how)
            for k, st in enumerate(steps):
                st["id"] = f"S{k + 1}"
            out.append({**base_q, "id": qid, "marks": _fmt(total) if total else "", "marks_from": " / ".join(sorted(hows)),
                        "choice_rule": "single", "options": [{"id": "A", "steps": steps}]})
        else:
            st, how = _part_steps(q["head"][1:], total or Fraction(0), generic, tick)
            out.append({**base_q, "id": qid, "marks": _fmt(total) if total else "", "marks_from": how if total else "",
                        "choice_rule": "single", "options": [{"id": "A", "steps": st}]})
    return out


def groups_over_pick(doc: dict, attempted: set[str]) -> list[str]:
    """'Any k of n' groups (D36) with more than k parts attempted, e.g. ['Q1: 6 parts attempted, 5 count']."""
    groups: dict[str, tuple[int, list[str]]] = {}
    for q in doc.get("questions", []):
        if q.get("group") and q.get("pick"):
            groups.setdefault(q["group"], (int(q["pick"]), []))[1].append(q["id"])
    return [f"{g}: {n} parts attempted, only {k} count" for g, (k, ids) in groups.items()
            if (n := sum(1 for i in ids if i in attempted)) > k]


def max_ticks(scheme: Scheme, doc: dict | None) -> int:
    """The paper's maximum in ticks: an 'any k of n' group (D36) counts only its k largest parts."""
    meta = {q["id"]: q for q in (doc or {}).get("questions", [])}
    total, groups = 0, {}
    for q in scheme.questions:
        m = meta.get(q.id, {})
        if m.get("group") and m.get("pick"):
            groups.setdefault(m["group"], (int(m["pick"]), []))[1].append(q.max_ticks)
        else:
            total += q.max_ticks
    return total + sum(sum(sorted(v, reverse=True)[:k]) for k, v in groups.values())


def doc_max_ticks(doc: dict) -> int:
    """Maximum ticks of a scheme document (drafts too): each question's largest option; an 'any k of n' group
    (D36) counts only its k largest parts."""
    total, groups = 0, {}
    for q in doc.get("questions", []):
        best = max((sum(int(st.get("ticks", 0) or 0) for st in o.get("steps", [])) for o in q.get("options", [])), default=0)
        if q.get("group") and q.get("pick"):
            groups.setdefault(q["group"], (int(q["pick"]), []))[1].append(best)
        else:
            total += best
    return total + sum(sum(sorted(v, reverse=True)[:k]) for k, v in groups.values())


def paper_max(text: str) -> Fraction | None:
    """'Maximum Marks : 40' printed on the question paper; None when it is not printed."""
    m = re.search(r"Max(?:imum|\.)?\s*Marks?\s*[:\-–]?\s*(\d{1,3})\b", text or "", re.I)
    return Fraction(int(m.group(1))) if m else None
