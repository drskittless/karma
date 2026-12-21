"""Score OCR bake-off predictions against D/truth.jsonl.

Prediction contract, one file per page at <preds>/<candidate>/<page>.json:
  {"page":"P01","candidate":"name",
   "lines":[{"text":"...","conf":float|null,"bbox":[x0,y0,x1,y1]|null}],
   "raw":"full raw model output","seconds":float,"peak_rss_mb":float}

Usage:
  python -m research.ocr_bakeoff.score --data <KARMA_DATA_DIR>/bakeoff
Writes <out>/results.json and <out>/results.md (out defaults to --data).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
from pathlib import Path

from karma import paths

# --------------------------------------------------------------------------- normaliser

_PREMAP = [
    ("```", " "), ("**", ""), ("$", " "),
    ("×", "*"), ("✕", "*"), ("·", "*"), ("⋅", "*"), ("∙", "*"), ("∗", "*"),
    ("÷", "/"), ("∕", "/"), ("−", "-"), ("–", "-"), ("—", "-"), ("‐", "-"),
    ("√", "\\sqrt "), ("²", "^2"), ("³", "^3"), ("¹", "^1"), ("⁰", "^0"),
    ("ϑ", "θ"), ("Π", "π"), ("º", "°"), ("“", '"'), ("”", '"'),
]
_SYMBOLS = {
    "times": "*", "cdot": "*", "ast": "*", "div": "/", "pm": "±", "mp": "∓",
    "neq": "≠", "ne": "≠", "le": "≤", "leq": "≤", "leqslant": "≤", "ge": "≥",
    "geq": "≥", "geqslant": "≥", "lt": "<", "gt": ">", "circ": "°", "degree": "°",
    "infty": "∞", "to": "→", "rightarrow": "→", "Rightarrow": "⇒", "implies": "⇒",
    "therefore": "∴", "because": "∵", "angle": "∠", "triangle": "Δ", "Delta": "Δ",
    "theta": "θ", "vartheta": "θ", "pi": "π", "alpha": "α", "beta": "β",
    "gamma": "γ", "phi": "φ", "varphi": "φ", "lambda": "λ", "mu": "μ",
    "sigma": "σ", "omega": "ω", "prime": "'", "dots": "...", "ldots": "...",
    "cdots": "...", "quad": "", "qquad": "", "left": "", "right": "", "big": "",
    "Big": "", "bigl": "", "bigr": "", "Bigl": "", "Bigr": "", "displaystyle": "",
    "limits": "", "nonumber": "", "hline": "",
}
_FUNCS = {"sin", "cos", "tan", "cot", "sec", "csc", "cosec", "log", "ln", "exp"}
_TEXT_CMDS = {"text", "mathrm", "mathbf", "mathit", "operatorname", "textbf", "textrm",
              "mbox", "boldsymbol", "mathsf", "textit", "underline", "overline"}
_ESCAPED = {"{": "(", "}": ")", "%": "%", "$": "", "&": "", "#": "#", "_": "_",
            ",": "", ";": "", ":": "", "!": "", " ": "", "(": "", ")": "",
            "[": "", "]": "", "\\": " ", "|": "|"}
_TOKEN = re.compile(r"\\[A-Za-z]+|\\.|\s+|.", re.S)
_ATOM = re.compile(r"\d+(?:\.\d+)?|[A-Za-z]|[θπαβγφλμσω°∞]")


def _enclosed(s: str) -> bool:
    if len(s) < 2 or s[0] != "(" or s[-1] != ")":
        return False
    depth = 0
    for i, ch in enumerate(s):
        depth += ch == "("
        depth -= ch == ")"
        if depth == 0 and i < len(s) - 1:
            return False
    return True


def _wrap(s: str) -> str:
    return s if (_ATOM.fullmatch(s) or _enclosed(s)) else f"({s})"


class _Conv:
    def __init__(self, text: str):
        self.t = _TOKEN.findall(text)
        self.i = 0

    def _skip_ws(self):
        while self.i < len(self.t) and self.t[self.i].isspace():
            self.i += 1

    def _peek(self):
        self._skip_ws()
        return self.t[self.i] if self.i < len(self.t) else None

    def seq(self, stop=None) -> str:
        out = []
        while self.i < len(self.t):
            tok = self.t[self.i]
            if stop and tok == stop:
                self.i += 1
                break
            piece = self.one()
            # A fraction right after a digit must not fuse with it ("13\frac{1}{2}" is not "131/2").
            if tok in ("\\frac", "\\dfrac", "\\tfrac", "\\cfrac") and piece[:1].isdigit():
                prev = "".join(out).rstrip()
                if prev[-1:].isdigit():
                    piece = f"({piece})"
            out.append(piece)
        return "".join(out)

    def arg(self, digit_run=False) -> str:
        tok = self._peek()
        if tok is None:
            return ""
        if tok == "{":
            self.i += 1
            return self.seq("}")
        if tok == "(":                       # plain-text style: sqrt(...) / x^(n+1)
            self.i += 1
            return self.seq(")")
        if digit_run and tok.isdigit():
            run = ""
            while self.i < len(self.t) and (self.t[self.i].isdigit() or self.t[self.i] == "."):
                run += self.t[self.i]
                self.i += 1
            return run
        return self.one()

    def one(self) -> str:
        tok = self.t[self.i]
        self.i += 1
        if tok.isspace() or tok in "~":
            return ""
        if tok == "{":
            return self.seq("}")
        if tok == "}":
            return ""
        if tok in "^_":
            a = self.arg()
            if a == "°":
                return "°"
            return tok + _wrap(a) if a else ""
        if tok.startswith("\\") and len(tok) == 2 and not tok[1].isalpha():
            return _ESCAPED.get(tok[1], tok[1])
        if not tok.startswith("\\"):
            return tok
        name = tok[1:]
        if name in ("frac", "dfrac", "tfrac", "cfrac"):
            a, b = self.arg(), self.arg()
            return f"{_wrap(a)}/{_wrap(b)}"
        if name == "sqrt":
            idx = ""
            if self._peek() == "[":
                self.i += 1
                idx = self.seq("]")
            a = self.arg(digit_run=True)
            return f"sqrt[{idx}]({a})" if idx else f"sqrt({a})"
        if name in ("left", "right", "bigl", "bigr", "Bigl", "Bigr", "big", "Big"):
            if self._peek() == ".":
                self.i += 1
            return ""
        if name in _TEXT_CMDS:
            return self.arg()
        if name in _FUNCS:
            return name
        if name in _SYMBOLS:
            return _SYMBOLS[name]
        return name


def normalise(text: str | None) -> str:
    """Map LaTeX / markdown / plain-text maths to one canonical linear string."""
    if not text:
        return ""
    s = re.sub(r"```[A-Za-z]*", " ", text)
    for a, b in _PREMAP:
        s = s.replace(a, b)
    s = _Conv(s).seq()
    s = re.sub(r"\s+", "", s)
    return s.strip(".,;")


# --------------------------------------------------------------------------- sympy

_GREEK_NAMES = {"θ": "theta", "π": "pi", "α": "alpha", "β": "beta", "γ": "gamma",
                "φ": "phi", "λ": "lamda", "μ": "mu", "σ": "sigma", "ω": "omega"}
_ALLOWED = re.compile(r"[0-9A-Za-z_+\-*/^().=°θπαβγφλμσω\[\]]*")
_FN_NOPAREN = re.compile(r"(sin|cos|tan|cot|sec|csc|cosec|log|ln)(?:\^(\d))?(\d+(?:\.\d+)?°?|[A-Za-zθαβ])")
_PT = [0.37, 1.13, 2.71]
_SUBSCRIPT = r"[A-Za-z]_\(?(?:\d+|[A-Za-z])\)?"


def _tower(s: str) -> bool:
    """True if some exponent itself contains a power (2^2^x, 7^(2^9)): too costly to evaluate."""
    for m in re.finditer(r"\^", s):
        i = m.end()
        if i < len(s) and s[i] == "(":
            depth, j = 0, i
            while j < len(s):
                depth += (s[j] == "(") - (s[j] == ")")
                if depth == 0:
                    break
                j += 1
            operand, after = s[i:j + 1], s[j + 1:j + 2]
        else:
            a = re.match(r"\d+(?:\.\d+)?|.", s[i:])
            operand, after = (a[0] if a else ""), s[i + len(a[0]) if a else i:][:1]
        if "^" in operand or after == "^":
            return True
    return False


def _side_to_sympy(side: str):
    import sympy
    from sympy.parsing.sympy_parser import parse_expr, standard_transformations

    if not side or re.search(r"\^\(?\d{3,}", side) or "[" in side or _tower(side):
        return None
    s = _FN_NOPAREN.sub(lambda m: f"{m[1]}({m[3]})" + (f"^{m[2]}" if m[2] else ""), side)
    s = re.sub(r"(\d+(?:\.\d+)?)°", r"(\1*π/180)", s).replace("°", "")
    if "_" in re.sub(_SUBSCRIPT, "", s):
        return None
    toks = re.findall(_SUBSCRIPT + r"|sqrt|sin|cos|tan|cot|sec|cosec|csc|log|ln|exp|\d+(?:\.\d+)?|[A-Za-z]|[θπαβγφλμσω]|\*\*|.", s)
    fns = _FUNCS | {"sqrt", "csc"}
    out, prev = [], "op"
    for tok in toks:
        is_fn = tok in fns
        is_val = not is_fn and (tok[0].isdigit() or tok[0].isalpha())
        if (is_val or is_fn or tok == "(") and prev in ("val", ")"):
            out.append("*")                      # implicit multiplication
        if tok == "cosec":
            tok = "csc"
        elif tok in _GREEK_NAMES:
            tok = "pi" if tok == "π" else "_g_" + _GREEK_NAMES[tok]
        elif is_val and (tok.isalpha() or "_" in tok):
            tok = "_v_" + re.sub(r"[_()]", "", tok)
        out.append("**" if tok == "^" else tok)
        prev = "val" if is_val else (")" if tok == ")" else "op")
    expr = "".join(out)
    names = set(re.findall(r"_[vg]_[A-Za-z0-9]+", expr))
    local = {n: sympy.Symbol(n[3:]) for n in names}
    local.update({"pi": sympy.pi, "sqrt": sympy.sqrt, "sin": sympy.sin, "cos": sympy.cos,
                  "tan": sympy.tan, "cot": sympy.cot, "sec": sympy.sec, "csc": sympy.csc,
                  "log": sympy.log, "ln": sympy.log, "exp": sympy.exp})
    try:
        return parse_expr(expr, local_dict=local, global_dict={"__builtins__": {}, "Integer": sympy.Integer,
                          "Float": sympy.Float, "Rational": sympy.Rational, "Symbol": sympy.Symbol},
                          transformations=standard_transformations)
    except Exception:
        return None


def to_sympy(canon: str):
    """Canonical string -> list of sympy sides (split on '='), or None if unparseable."""
    if not canon or not _ALLOWED.fullmatch(canon):
        return None
    sides = [_side_to_sympy(p) for p in canon.split("=")]
    return None if any(s is None for s in sides) else sides


def _zero(expr) -> bool | None:
    """Is expr identically zero? Numeric check at fixed points; None if not evaluable."""
    syms = sorted(expr.free_symbols, key=str)
    seen = False
    for k in range(3):
        sub = {s: _PT[(k + j) % 3] + 0.11 * j for j, s in enumerate(syms)}
        try:
            v = complex(expr.subs(sub).evalf())
        except Exception:
            continue
        if math.isnan(v.real) or math.isinf(v.real):
            continue
        seen = True
        if abs(v) > 1e-7:
            return False
        if not syms:
            break
    return True if seen else None


def equivalent(a: str, b: str) -> bool | None:
    """SymPy equivalence of two canonical strings, side by side. None if `a` unparseable."""
    sa = to_sympy(a)
    if sa is None:
        return None
    sb = to_sympy(b)
    if sb is None or len(sa) != len(sb):
        return False
    try:
        return all(_zero(x - y) is True for x, y in zip(sa, sb))
    except Exception:
        return False


def equation_truth(canon: str, identity: bool = True) -> bool | None:
    """Truth value of a single-'=' equation. With identity=True, a symbolic equation that
    is not an identity counts as False; with identity=False it is undecidable (None)."""
    if canon.count("=") != 1:
        return None
    sides = to_sympy(canon)
    if sides is None:
        return None
    try:
        d = sides[0] - sides[1]
        z = _zero(d)
    except Exception:
        return None
    if z is None:
        return None
    if z or not d.free_symbols or identity:
        return bool(z)
    return None


# --------------------------------------------------------------------------- metrics

def levenshtein(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def align(truth: list[dict], preds: list[dict], skip_pred_cost: float = 0.5) -> list[int | None]:
    """Return, for each truth line, the index of its matched prediction (or None).
    Truth dicts need "canon" and "bbox"; pred dicts need "canon" and optional "bbox"."""
    if preds and all(p.get("bbox") for p in preds) and all(t.get("bbox") for t in truth):
        pairs = sorted(((iou(t["bbox"], p["bbox"]), i, j) for i, t in enumerate(truth)
                        for j, p in enumerate(preds)), reverse=True)
        match: list[int | None] = [None] * len(truth)
        used = set()
        for v, i, j in pairs:
            if v < 0.1:
                break
            if match[i] is None and j not in used:
                match[i] = j
                used.add(j)
        return match
    n, m = len(truth), len(preds)

    def sub(i, j):
        t, p = truth[i]["canon"], preds[j]["canon"]
        return min(1.0, levenshtein(t, p) / max(len(t), 1))

    INF = float("inf")
    D = [[INF] * (m + 1) for _ in range(n + 1)]
    D[0][0] = 0.0
    back = {}
    for i in range(n + 1):
        for j in range(m + 1):
            if i and D[i - 1][j] + 1 < D[i][j]:
                D[i][j], back[i, j] = D[i - 1][j] + 1, (i - 1, j)
            if j and D[i][j - 1] + skip_pred_cost < D[i][j]:
                D[i][j], back[i, j] = D[i][j - 1] + skip_pred_cost, (i, j - 1)
            if i and j and D[i - 1][j - 1] + sub(i - 1, j - 1) < D[i][j]:
                D[i][j], back[i, j] = D[i - 1][j - 1] + sub(i - 1, j - 1), (i - 1, j - 1)
    match = [None] * n
    i, j = n, m
    while (i, j) != (0, 0):
        pi, pj = back[i, j]
        if pi == i - 1 and pj == j - 1:
            match[i - 1] = j - 1
        i, j = pi, pj
    return match


def numbers(canon: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", canon)


def auroc(scores: list[float], labels: list[bool]) -> float | None:
    pos = sum(labels)
    neg = len(labels) - pos
    if not pos or not neg:
        return None
    order = sorted(range(len(scores)), key=lambda k: scores[k])
    ranks = [0.0] * len(scores)
    k = 0
    while k < len(order):
        e = k
        while e + 1 < len(order) and scores[order[e + 1]] == scores[order[k]]:
            e += 1
        for q in range(k, e + 1):
            ranks[order[q]] = (k + e) / 2 + 1
        k = e + 1
    rsum = sum(r for r, y in zip(ranks, labels) if y)
    return (rsum - pos * (pos + 1) / 2) / (pos * neg)


def _pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, math.ceil(q * len(xs)) - 1))]


# --------------------------------------------------------------------------- scoring

def load_truth(path: Path) -> dict[str, list[dict]]:
    pages: dict[str, list[dict]] = {}
    for row in path.read_text(encoding="utf-8").splitlines():
        if row.strip():
            r = json.loads(row)
            r["canon"] = normalise(r["latex"])
            pages.setdefault(r["page"], []).append(r)
    for rows in pages.values():
        rows.sort(key=lambda r: r["line"])
    return pages


def _pred_lines(doc: dict) -> list[dict]:
    out = []
    for ln in doc.get("lines") or []:
        parts = [p for p in str(ln.get("text") or "").split("\n") if p.strip()]
        for p in parts:
            out.append({"canon": normalise(p), "conf": ln.get("conf"),
                        "bbox": ln.get("bbox") if len(parts) == 1 else None})
    return [p for p in out if p["canon"]]


def score_candidate(truth: dict[str, list[dict]], cand_dir: Path) -> dict:
    rows, secs, rss, missing, extra = [], [], [], [], 0
    for page, tlines in sorted(truth.items()):
        f = cand_dir / f"{page}.json"
        doc = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        if doc is None:
            missing.append(page)
        else:
            if doc.get("seconds") is not None:
                secs.append(float(doc["seconds"]))
            if doc.get("peak_rss_mb") is not None:
                rss.append(float(doc["peak_rss_mb"]))
        preds = _pred_lines(doc) if doc else []
        match = align(tlines, preds)
        extra += len(preds) - sum(m is not None for m in match)
        for t, m in zip(tlines, match):
            p = preds[m] if m is not None else {"canon": "", "conf": None}
            tc, pc = t["canon"], p["canon"]
            tn, pn = numbers(tc), numbers(pc)
            tp = sum(min(tn.count(x), pn.count(x)) for x in set(tn))
            eq_truth = None if t.get("false_equation") is None else (not t["false_equation"])
            rows.append({
                "page": page, "line": t["line"], "kind": t["kind"], "truth": tc, "pred": pc,
                "matched": m is not None, "edits": levenshtein(tc, pc), "len": len(tc),
                "exact": tc == pc, "conf": p.get("conf"), "equiv": equivalent(tc, pc),
                "pred_parses": to_sympy(pc) is not None,
                "num_tp": tp, "num_t": len(tn), "num_p": len(pn),
                "truth_tv": eq_truth,
                "pred_tv": equation_truth(pc, identity=True) if eq_truth is not None else None,
                "false_equation": t.get("false_equation"),
            })
    res = {"pages_scored": len(truth), "missing_pages": missing, "extra_pred_lines": extra,
           "sec_per_page_median": statistics.median(secs) if secs else None,
           "sec_per_page_p95": _pct(secs, 0.95), "peak_rss_mb": max(rss) if rss else None}
    for kind in ("all", "human", "synthetic"):
        res[kind] = _summary([r for r in rows if kind == "all" or r["kind"] == kind])
    res["lines"] = rows
    return res


def _rate(a, b):
    return round(a / b, 4) if b else None


def _summary(rows: list[dict]) -> dict:
    parse = [r for r in rows if r["equiv"] is not None]
    eqs = [r for r in rows if r["truth_tv"] is not None]
    falses = [r for r in rows if r["false_equation"] is True]
    tp = sum(r["num_tp"] for r in rows)
    nt, npred = sum(r["num_t"] for r in rows), sum(r["num_p"] for r in rows)
    prec, rec = (tp / npred if npred else 0.0), (tp / nt if nt else 0.0)
    confd = [r for r in rows if r["conf"] is not None]
    au = auroc([float(r["conf"]) for r in confd], [r["exact"] for r in confd]) if confd else None
    return {
        "n_lines": len(rows),
        "matched_rate": _rate(sum(r["matched"] for r in rows), len(rows)),
        "cer": _rate(sum(r["edits"] for r in rows), sum(r["len"] for r in rows)),
        "exact_rate": _rate(sum(r["exact"] for r in rows), len(rows)),
        "sympy_truth_parseable": len(parse),
        "sympy_pred_parse_rate": _rate(sum(r["pred_parses"] for r in parse), len(parse)),
        "sympy_equiv_rate": _rate(sum(bool(r["equiv"]) for r in parse), len(parse)),
        "digit_f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else (None if not nt else 0.0),
        "n_equation_lines": len(eqs),
        "truth_flip_rate": _rate(sum(r["pred_tv"] is not None and r["pred_tv"] != r["truth_tv"] for r in eqs), len(eqs)),
        "truth_undecided_rate": _rate(sum(r["pred_tv"] is None for r in eqs), len(eqs)),
        "n_false_equation_lines": len(falses),
        "correction_rate": _rate(sum(r["pred_tv"] is True for r in falses), len(falses)),
        "conf_lines": len(confd),
        "conf_auroc": round(au, 4) if au is not None else None,
    }


def to_markdown(results: dict) -> str:
    cols = [("cer", "CER"), ("exact_rate", "Exact"), ("sympy_equiv_rate", "SymPy eq"),
            ("sympy_pred_parse_rate", "Parse"), ("digit_f1", "Digit F1"),
            ("truth_flip_rate", "Flip"), ("correction_rate", "Correction"),
            ("conf_auroc", "Conf AUROC")]
    out = ["# OCR bake-off results", "",
           "Lower is better for CER, Flip and Correction. Flip = equation truth value differs "
           "(mark-flip proxy); Correction = reader turned a FALSE student equation into a true one.", ""]
    for kind in ("all", "human", "synthetic"):
        out += [f"## {kind}", "",
                "| Candidate | Lines | " + " | ".join(c[1] for c in cols) + " | s/page med | s/page p95 | Peak RSS MB |",
                "|---" * (len(cols) + 5) + "|"]
        for name, r in results.items():
            s = r[kind]
            cells = ["-" if s[k] is None else f"{s[k]:.3f}" for k, _ in cols]
            fmt = lambda v: "-" if v is None else f"{v:.1f}"
            out.append(f"| {name} | {s['n_lines']} | " + " | ".join(cells) +
                       f" | {fmt(r['sec_per_page_median'])} | {fmt(r['sec_per_page_p95'])} | {fmt(r['peak_rss_mb'])} |")
        out.append("")
    for name, r in results.items():
        if r["missing_pages"]:
            out.append(f"- {name}: missing pages {', '.join(r['missing_pages'])}")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(paths.data_dir() / "bakeoff"))
    ap.add_argument("--preds", help="predictions root (default <data>/preds)")
    ap.add_argument("--out", help="output dir (default <data>)")
    ap.add_argument("--candidates", nargs="*")
    a = ap.parse_args(argv)
    data = Path(a.data)
    preds = Path(a.preds) if a.preds else data / "preds"
    out = Path(a.out) if a.out else data
    truth = load_truth(data / "truth.jsonl")
    names = a.candidates or sorted(p.name for p in preds.iterdir() if p.is_dir())
    results = {n: score_candidate(truth, preds / n) for n in names}
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    md = to_markdown(results)
    (out / "results.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
