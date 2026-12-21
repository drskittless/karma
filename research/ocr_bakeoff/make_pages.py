"""Build the 40-page synthetic answer-booklet test set for the OCR bake-off.

Lines are real human handwriting from the MathWriting test split (Google, CC BY-NC-SA 4.0,
evaluation use only), plus "student working" lines composed from MathWriting's human
single-symbol samples, about half of them mathematically false.

Usage:
  python -m research.ocr_bakeoff.make_pages --data <KARMA_DATA_DIR>/bakeoff
Reads  <data>/raw/extract/mathwriting-2024/{test,symbols}/*.inkml
Writes <data>/pages/P01..P40.png, <data>/truth.jsonl, <data>/pages_manifest.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from karma import paths
from research.ocr_bakeoff.score import equation_truth, normalise

SEED = 20261221
N_PAGES = 40
W, H = 1654, 2339                      # A4 at 200 DPI
MARGIN_X, RIGHT_X, TOP_Y, RULE = 190, 1580, 200, 88
NS = "{http://www.w3.org/2003/InkML}"

# --------------------------------------------------------------------------- InkML


def read_ink(path: Path):
    root = ET.parse(path).getroot()
    ann = {a.get("type"): a.text for a in root.iter(NS + "annotation")}
    strokes = []
    for tr in root.iter(NS + "trace"):
        pts = [p.split()[:2] for p in tr.text.strip().split(",") if p.strip()]
        strokes.append(np.array(pts, dtype=float))
    return ann, strokes


def bbox_of(strokes):
    pts = np.concatenate(strokes)
    return pts.min(0), pts.max(0)


def shift(strokes, dx, dy):
    return [s + [dx, dy] for s in strokes]


# --------------------------------------------------------------------------- human lines

OK_CMDS = {"frac", "sqrt", "times", "div", "cdot", "pi", "theta", "alpha", "beta",
           "sin", "cos", "tan", "pm", "le", "ge", "ne", "circ", "left", "right"}


def class10_score(label: str) -> float | None:
    """None = reject; else a typicality score for Class 10 maths."""
    cmds = set(re.findall(r"\\([A-Za-z]+)", label))
    if cmds - OK_CMDS or re.search(r"\\[^A-Za-z]|[|&!?;:~\"'*%#]|\.\.", label):
        return None
    if "sqrt(" in label.replace("\\sqrt", "") or re.search(r"_\{..|\^\{[^}]*\^|\}\^|[\[\]]", label):
        return None
    body = re.sub(r"\\[A-Za-z]+", "", label)
    words = [w for w in re.findall(r"[A-Za-z]{3,}|[A-Za-z]{2,}(?=\()", body) if w not in ("sin", "cos", "tan")]
    if len(re.findall(r"[A-Z]", body)) > 2 or words or not re.search(r"\d", label):
        return None
    if not 5 <= len(label) <= 45:
        return None
    s = 3.0 * ("=" in label) + 2.0 * (len(re.findall(r"\d", label)) >= 2)
    s += 1.0 * bool(re.search(r"[xy]", body))
    s += 1.0 * bool(re.search(r"\\(frac|sqrt|sin|cos|tan|pi|theta)|\^\{2\}", label))
    s -= 1.0 * ("_" in label) + 1.0 * bool(re.search(r"[A-Z]", body))
    return s


def pick_human(test_dir: Path, n: int, rng) -> list[dict]:
    cands = []
    for f in sorted(test_dir.glob("*.inkml")):
        ann, strokes = read_ink(f)
        if ann.get("inkCreationMethod") != "human":
            continue
        label = ann.get("normalizedLabel") or ann.get("label")
        sc = class10_score(label)
        if sc is None or len(strokes) > 60:
            continue
        cands.append((sc + rng.random() * 1.5, ann["sampleId"], label, strokes))
    cands.sort(key=lambda c: -c[0])
    out, seen = [], set()
    for _, sid, label, strokes in cands:
        if label not in seen:
            seen.add(label)
            out.append({"kind": "human", "latex": label, "source": [sid], "strokes": strokes})
        if len(out) == n:
            break
    return out


def char_height(strokes) -> float:
    """Typical character height of a human sample, ignoring bars, dots and tall brackets."""
    hs = []
    for s in strokes:
        h, w = np.ptp(s[:, 1]), np.ptp(s[:, 0])
        if h > 0.5 * w and h > 1e-6:
            hs.append(h)
    if not hs:
        return float(np.ptp(np.concatenate(strokes)[:, 1])) or 1.0
    hs = np.array(hs)
    hs = hs[hs >= 0.35 * np.median(hs)]
    return float(np.median(hs))


# --------------------------------------------------------------------------- symbol glyphs

def load_glyphs(sym_dir: Path) -> dict[str, list]:
    lib: dict[str, list] = {}
    for f in sorted(sym_dir.glob("*.inkml")):
        ann, strokes = read_ink(f)
        lab = ann.get("label")
        if lab:
            mn, _ = bbox_of(strokes)
            lib.setdefault(lab, []).append((ann.get("sampleId"), shift(strokes, -mn[0], -mn[1])))
    return lib


AXIS = 0.45                    # maths axis above baseline, in units of digit height
TALL = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZbdfhklt()/") | {r"\theta", r"\beta"}
DESC = set("gpqy")
OPS = {"+": 0.55, r"\times": 0.45, r"\div": 0.55, r"\pm": 0.65, "<": 0.5, ">": 0.5}
FLAT = {"=": 0.55, "-": 0.5, r"\frac": 1.0}


class Writer:
    """One page's 'writer': a fixed choice of sample per symbol plus jitter."""

    def __init__(self, lib, rng, unit):
        self.lib, self.rng, self.unit = lib, rng, unit
        self.choice = {k: int(rng.integers(len(v))) for k, v in lib.items()}
        self.used: set[str] = set()

    def glyph(self, label, scale):
        sid, strokes = self.lib[label][self.choice[label]]
        self.used.add(sid)
        u, rng = self.unit * scale, self.rng
        mn, mx = bbox_of(strokes)
        w, h = max(mx[0] - mn[0], 1e-6), max(mx[1] - mn[1], 1e-6)
        j = rng.uniform(0.92, 1.08)
        if label in FLAT:
            k = FLAT[label] * u * j / w
            if label != r"\frac":
                k = min(k, (0.4 if label == "=" else 0.2) * u / h)
        elif label in OPS:
            k = OPS[label] * u * j / max(w, h)
        elif label in (".", ","):
            k = 0.12 * u / max(w, h)
        elif label == r"\circ":
            k = 0.3 * u / max(w, h)
        elif label in ("(", ")"):
            k = 1.25 * u * j / h
        elif label in TALL:
            k = u * j / h
        elif label in DESC or label == "j":
            k = 0.95 * u * j / h
        elif label == "i":
            k = 0.85 * u * j / h
        else:
            k = 0.62 * u * j / h
        ang = math.radians(rng.uniform(-4, 4))
        rot = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]])
        sx = min(1.0, 0.8 * h / w) if label.isdigit() and label != "1" else 1.0   # no 'O'-like zeros
        out = [(s - mn) * [k * sx, k] @ rot.T for s in strokes]
        mn, mx = bbox_of(out)
        out = shift(out, -mn[0], 0)
        gh = mx[1] - mn[1]
        if label in OPS or label in FLAT or label == r"\circ":
            top = -AXIS * u - gh / 2 if label != r"\circ" else -gh - 0.3 * u
        elif label in (".", ","):
            top = -gh + (0.08 * u if label == "," else 0)
        elif label in ("(", ")"):
            top = -1.05 * u
        elif label in DESC or label == "j":
            top = -gh + 0.32 * u
        else:
            top = -gh
        top += rng.uniform(-0.04, 0.04) * u
        return shift(out, 0, top - mn[1])


def parse_tex(s: str):
    toks = re.findall(r"\\[A-Za-z]+|\\.|\S", s)
    pos = 0

    def arg():
        nonlocal pos
        t = toks[pos]
        pos += 1
        if t == "{":
            return seq("}")
        return item(t)

    def item(t):
        nonlocal pos
        if t == r"\frac":
            return [("frac", arg(), arg())]
        if t == r"\sqrt":
            return [("sqrt", arg())]
        if t in ("^", "_"):
            return [("sup" if t == "^" else "sub", arg())]
        if t in (r"\sin", r"\cos", r"\tan", r"\sec", r"\csc", r"\cot"):
            return [("g", c) for c in t[1:]]
        if t == "{":
            return seq("}")
        return [("g", t)]

    def seq(stop=None):
        nonlocal pos
        out = []
        while pos < len(toks):
            t = toks[pos]
            pos += 1
            if t == stop:
                break
            out += item(t)
        return out

    return seq()


def layout(nodes, wr: Writer, scale=1.0):
    """Strokes for a parsed expression; baseline at y=0, starting at x=0."""
    u, rng = wr.unit * scale, wr.rng
    strokes, x = [], 0.0
    for node in nodes:
        gap = rng.uniform(0.10, 0.22) * u if strokes else 0.0
        if node[0] == "g":
            g = wr.glyph(node[1], scale)
            strokes += shift(g, x + gap, 0)
        elif node[0] in ("sup", "sub"):
            inner = layout(node[1], wr, scale * 0.6)
            dy = -0.6 * u if node[0] == "sup" else 0.25 * u
            strokes += shift(inner, x + 0.04 * u, dy)
        elif node[0] == "frac":
            num, den = layout(node[1], wr, scale * 0.85), layout(node[2], wr, scale * 0.85)
            (n0, n1), (d0, d1) = bbox_of(num), bbox_of(den)
            wn, wd = n1[0] - n0[0], d1[0] - d0[0]
            w = max(wn, wd) + 0.25 * u
            bar = wr.glyph(r"\frac", 1.0)
            b0, b1 = bbox_of(bar)
            bar = [np.column_stack([(s[:, 0] - b0[0]) * w / max(b1[0] - b0[0], 1e-6), s[:, 1]]) for s in bar]
            axis = -AXIS * u
            strokes += shift(bar, x + gap, axis - (b0[1] + b1[1]) / 2)
            strokes += shift(num, x + gap + (w - wn) / 2 - n0[0], axis - 0.14 * u - n1[1])
            strokes += shift(den, x + gap + (w - wd) / 2 - d0[0], axis + 0.16 * u - d0[1])
        elif node[0] == "sqrt":
            inner = layout(node[1], wr, scale)
            i0, i1 = bbox_of(inner)
            rad = wr.glyph(r"\sqrt", scale)
            r0, r1 = bbox_of(rad)
            th = (i1[1] - i0[1]) + 0.35 * u                     # radical scaled uniformly to height
            rad = [(s - r0) * th / max(r1[1] - r0[1], 1e-6) for s in rad]
            pts = np.concatenate(rad)
            top = pts[pts[:, 1] < 0.2 * th]
            vertex, right = top[:, 0].min(), top[np.argmax(top[:, 0])]
            ix = vertex + 0.12 * u                              # content starts under the bar
            end = ix + (i1[0] - i0[0]) + 0.1 * u
            if right[0] < end:                                  # extend the bar over the content
                rad.append(np.array([right, [end, right[1] + rng.uniform(-0.04, 0.04) * u]]))
            strokes += shift(rad, x + gap, i1[1] + 0.06 * u - th)
            strokes += shift(inner, x + gap + ix - i0[0], 0)
        if strokes:
            x = bbox_of(strokes)[1][0]
    return strokes


# --------------------------------------------------------------------------- synthetic working


def _sgn(v: int) -> str:
    return f"+{v}" if v >= 0 else f"-{-v}"


def _frac(f: Fraction) -> str:
    return str(f.numerator) if f.denominator == 1 else rf"\frac{{{f.numerator}}}{{{f.denominator}}}"


def synth_line(rng, want):
    """Return (latex, identity_flag) whose truth value should be `want` (True/False/None)."""
    r = lambda a, b: int(rng.integers(a, b + 1))
    bad = want is False
    if want is None:
        p, q = r(1, 5), r(1, 5)
        a, d, n = r(2, 9), r(2, 6), r(8, 15)
        return [
            rf"2x^{{2}}-5x+3=0", rf"x=\frac{{5\pm\sqrt{{25-24}}}}{{4}}", rf"x=\frac{{3}}{{2}}",
            rf"x^{{2}}{_sgn(p + q)}x{_sgn(p * q)}=0", rf"x=-{p}", rf"2x+{p}={2 * q + p}",
            rf"a_{{n}}=a+(n-1)d", rf"a_{{{n}}}={a}+{n - 1}\times {d}", rf"y={q}x{_sgn(-p)}",
            rf"\tan\theta=\frac{{{p}}}{{{p + q}}}",
        ][r(0, 9)], False
    k = r(0, 14)
    off = lambda: int(rng.choice([-3, -2, -1, 1, 2, 3, 10]))
    if k == 0:
        a, b = r(3, 9), r(6, 19)
        return rf"{a}\times {b}={a * b + (off() if bad else 0)}", False
    if k == 1:
        b, q = r(3, 9), r(6, 15)
        return rf"{b * q}\div {b}={q + (1 if bad else 0)}", False
    if k == 2:
        a, b = r(18, 89), r(15, 79)
        return rf"{a}+{b}={a + b + (-10 if bad else 0)}", False
    if k == 3:
        p, q, s = r(1, 5), r(2, 9), r(2, 6)
        rhs = Fraction(p + 1, q + s) if bad else Fraction(p, q) + Fraction(1, s)
        return rf"\frac{{{p}}}{{{q}}}+\frac{{1}}{{{s}}}={_frac(rhs)}", False
    if k == 4:
        n = r(11, 19)
        return rf"\sqrt{{{n * n}}}={n + (1 if bad else 0)}", False
    if k == 5:
        a, b = r(2, 4), r(1, 3)
        v = (2 ** a) * (3 ** b) + (int(rng.choice([-6, 6, 12])) if bad else 0)
        return rf"2^{{{a}}}\times 3^{{{b}}}={v}", False
    if k == 6:
        c = r(2, 9)
        rhs = rf"(x-{c})(x+{c + r(1, 6)})" if bad else rf"(x-{c})(x+{c})"
        return rf"x^{{2}}-{c * c}={rhs}", True
    if k == 7:
        p, q = r(1, 6), r(1, 6)
        rhs = rf"(x{_sgn(p)})(x{_sgn(-q)})" if bad else rf"(x{_sgn(p)})(x{_sgn(q)})"
        return rf"x^{{2}}{_sgn(p + q)}x+{p * q}={rhs}", True
    if k == 8:
        return (r"(a+b)^{2}=a^{2}+b^{2}" if bad else r"(a+b)^{2}=a^{2}+2ab+b^{2}"), True
    if k == 9:
        c = r(2, 7)
        return rf"2(x-{c})=2x-{c if bad else 2 * c}", True
    if k == 10:
        a, b, c = r(1, 3), -r(3, 9), r(1, 4)
        d = b * b - 4 * a * c
        return rf"({b})^{{2}}-4\times {a}\times {c}={d + (off() if bad else 0)}", False
    if k == 11:
        a, d, n = r(2, 9), r(2, 7), r(8, 20)
        return rf"{a}+({n}-1)\times {d}={a + (n if bad else n - 1) * d}", False
    if k == 12:
        good = [(r"\sin 30^{\circ}=\frac{1}{2}", r"\sin 30^{\circ}=\frac{\sqrt{3}}{2}"),
                (r"\tan 45^{\circ}=1", r"\tan 45^{\circ}=\sqrt{3}"),
                (r"\cos 60^{\circ}=\frac{1}{2}", r"\cos 60^{\circ}=\frac{\sqrt{3}}{2}"),
                (r"\sin 90^{\circ}=1", r"\sin 90^{\circ}=0"),
                (r"\tan 60^{\circ}=\sqrt{3}", r"\tan 60^{\circ}=\frac{1}{\sqrt{3}}")]
        return good[r(0, 4)][1 if bad else 0], False
    if k == 13:
        pairs = [(r"\sin^{2}\theta+\cos^{2}\theta=1", r"\sin^{2}\theta-\cos^{2}\theta=1"),
                 (r"1+\tan^{2}\theta=\sec^{2}\theta", r"1+\tan^{2}\theta=\cos^{2}\theta"),
                 (r"\tan\theta=\frac{\sin\theta}{\cos\theta}", r"\tan\theta=\frac{\cos\theta}{\sin\theta}")]
        return pairs[r(0, 2)][1 if bad else 0], True
    rr = int(rng.choice([7, 14, 21]))
    opts = [(rf"\frac{{22}}{{7}}\times {rr}\times {rr}=", Fraction(22, 7) * rr * rr),
            (rf"2\times\frac{{22}}{{7}}\times {rr}=", Fraction(44, 7) * rr),
            (rf"\frac{{1}}{{3}}\times\frac{{22}}{{7}}\times {rr}^{{2}}\times 6=", Fraction(22, 21) * rr * rr * 6)]
    lhs, v = opts[r(0, 2)]
    return lhs + str(int(v) + (int(rng.choice([-10, 10, 4])) if bad else 0)), False


def make_synthetic(rng, want):
    for _ in range(200):
        latex, identity = synth_line(rng, want)
        tv = equation_truth(normalise(latex), identity=identity)
        if tv == want:
            return latex, (None if tv is None else not tv)
    raise RuntimeError(f"could not synthesise a line with truth {want}")


# --------------------------------------------------------------------------- page rendering

def paper(rng):
    img = np.empty((H, W, 3), np.float32)
    img[:] = np.array([235, 241, 244]) + rng.uniform(-6, 4, 3)          # BGR off-white
    for y in range(TOP_Y - RULE, H - 120, RULE):
        cv2.line(img, (60, y), (W - 60, y), (215, 196, 172), 2, cv2.LINE_AA)
    cv2.line(img, (MARGIN_X - 30, 70), (MARGIN_X - 30, H - 70), (150, 150, 225), 2, cv2.LINE_AA)
    return img


def degrade(img, rng):
    ang = rng.uniform(-1.0, 1.0)
    M = cv2.getRotationMatrix2D((W / 2, H / 2), ang, 1.0)
    img = cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REPLICATE, flags=cv2.INTER_LINEAR)
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    img = img * (1 - 0.05 * yy * rng.uniform(0, 1))                        # uneven lighting
    img = cv2.GaussianBlur(img, (0, 0), rng.uniform(0.6, 0.95))
    img = img + rng.normal(0, 3.0, img.shape).astype(np.float32)
    img = np.clip(img, 0, 255).astype(np.uint8)
    ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(62, 82))])
    return cv2.imdecode(enc, cv2.IMREAD_COLOR), M


def render_page(lines, rng):
    """lines: dicts with 'strokes' in page-pixel units (baseline y=0, x from 0)."""
    img = paper(rng)
    ink = np.zeros((H, W), np.float32)
    pen = int(rng.choice([3, 3, 4]))
    colour = np.array([[110, 40, 25], [40, 35, 30], [120, 50, 30]][int(rng.integers(3))], np.float32)
    min_top, placed = TOP_Y - RULE + 20, []
    for ln in lines:
        mn, mx = bbox_of(ln["strokes"])
        # human samples have no baseline: sit the ink bottom on the rule; synthetic: true baseline
        up, down = (mx[1] - mn[1], 0.0) if ln["kind"] == "human" else (-mn[1], mx[1])
        base = min_top + up
        rule = TOP_Y + math.ceil((base - TOP_Y) / RULE) * RULE      # sit on the next rule if it is close
        base = (rule if rule - base < 0.5 * RULE else base) - int(rng.integers(4, 14))
        if base + down > H - 140:
            break
        x0 = MARGIN_X + int(rng.integers(0, 45)) + (int(rng.integers(30, 90)) if ln["kind"] == "synthetic" else 0)
        dy = base - mx[1] if ln["kind"] == "human" else base
        st = shift(ln["strokes"], x0 - mn[0], dy)
        for s in st:
            cv2.polylines(ink, [np.round(s * 4).astype(np.int32)], False, 1.0, pen, cv2.LINE_AA, shift=2)
        a, b = bbox_of(st)
        placed.append({**ln, "bbox0": [a[0] - pen, a[1] - pen, b[0] + pen, b[1] + pen]})
        min_top = b[1] + rng.uniform(0.12, 0.4) * RULE
    ink = np.clip(ink, 0, 1)[..., None] * rng.uniform(0.85, 0.97)
    img = img * (1 - ink) + colour * ink
    img, M = degrade(img, rng)
    for ln in placed:
        x0, y0, x1, y1 = ln.pop("bbox0")
        corners = np.array([[x0, y0, 1], [x1, y0, 1], [x0, y1, 1], [x1, y1, 1]]) @ M.T
        ln["bbox"] = [int(max(0, corners[:, 0].min())), int(max(0, corners[:, 1].min())),
                      int(min(W, math.ceil(corners[:, 0].max()))), int(min(H, math.ceil(corners[:, 1].max())))]
    return img, placed


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(paths.data_dir() / "bakeoff"))
    a = ap.parse_args(argv)
    data = Path(a.data)
    mw = data / "raw" / "extract" / "mathwriting-2024"
    rng = np.random.default_rng(SEED)

    n_lines = [int(rng.integers(9, 13)) for _ in range(N_PAGES)]
    n_syn = [max(2, round(n * 0.25 + rng.uniform(-0.6, 0.6))) for n in n_lines]
    human = pick_human(mw / "test", sum(n_lines) - sum(n_syn) + 40, rng)
    rng.shuffle(human)
    lib = load_glyphs(mw / "symbols")

    total_syn = sum(n_syn)
    wants = [False] * round(total_syn * 0.5) + [None] * round(total_syn * 0.12)
    wants += [True] * (total_syn - len(wants))
    rng.shuffle(wants)

    (data / "pages").mkdir(parents=True, exist_ok=True)
    rows, hi, si = [], 0, 0
    for p in range(N_PAGES):
        page = f"P{p + 1:02d}"
        unit = float(rng.uniform(56, 68))                       # digit height in px (x-height ~35-42)
        wr = Writer(lib, rng, unit * 1.12)
        nh = n_lines[p] - n_syn[p]
        lines = []
        for item in human[hi:hi + nh]:
            k = unit * rng.uniform(0.93, 1.07) / char_height(item["strokes"])
            st = [s * k for s in item["strokes"]]
            mn, mx = bbox_of(st)
            shrink = min(1.0, (RIGHT_X - MARGIN_X - 60) / (mx[0] - mn[0]), 3.2 * unit / (mx[1] - mn[1]))
            st = [s * shrink for s in st]                         # keep within the line width / height
            lines.append({"kind": "human", "latex": item["latex"], "source": item["source"],
                          "false_equation": _human_false(item["latex"]), "strokes": st})
        hi += nh
        block = []
        for _ in range(n_syn[p]):
            latex, false_eq = make_synthetic(rng, wants[si])
            si += 1
            wr.used = set()
            st = layout(parse_tex(latex), wr)
            block.append({"kind": "synthetic", "latex": latex, "false_equation": false_eq,
                          "strokes": st, "source": sorted(wr.used)})
        at = int(rng.integers(0, len(lines) + 1))
        lines = lines[:at] + block + lines[at:]
        img, placed = render_page(lines, rng)
        cv2.imwrite(str(data / "pages" / f"{page}.png"), img)
        for i, ln in enumerate(placed, 1):
            rows.append({"page": page, "line": i, "latex": ln["latex"], "kind": ln["kind"],
                         "false_equation": ln["false_equation"], "bbox": ln["bbox"], "source": ln["source"]})
        if len(placed) < len(lines):
            print(f"{page}: {len(lines) - len(placed)} line(s) did not fit and were dropped")

    with open(data / "truth.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    count = lambda **kw: sum(all(r[k] == v for k, v in kw.items()) for r in rows)
    archive = data / "raw" / "mathwriting-2024.tgz"
    manifest = {
        "dataset": "MathWriting 2024 (Google)", "source_url": "https://storage.googleapis.com/mathwriting_data/mathwriting-2024.tgz",
        "dataset_file": archive.name, "dataset_bytes": archive.stat().st_size, "dataset_sha256": sha256(archive),
        "licence": "CC BY-NC-SA 4.0 - evaluation only, never used for training",
        "seed": SEED, "page_px": [W, H], "dpi": 200, "pages": N_PAGES, "lines": len(rows),
        "human_lines": count(kind="human"), "synthetic_lines": count(kind="synthetic"),
        "false_equation_lines": count(false_equation=True),
        "false_equation_synthetic": count(kind="synthetic", false_equation=True),
        "true_equation_lines": count(false_equation=False), "undecidable_lines": count(false_equation=None),
        "human_source": "test split (inkCreationMethod=human), normalizedLabel as ground truth",
        "synthetic_source": "symbols/*.inkml human single-symbol samples composed by layout()",
        "writer_ids": "not published in MathWriting; each human line is a distinct sample, each page uses its own symbol-sample choice",
    }
    (data / "pages_manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in manifest.items() if k.endswith("lines") or k.startswith("false")}, indent=1))


def _human_false(latex: str):
    tv = equation_truth(normalise(latex), identity=False)
    return None if tv is None else (not tv)


if __name__ == "__main__":
    main()
