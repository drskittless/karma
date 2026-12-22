"""Handwriting recognition candidates behind one interface (M08). Benchmark use only until measured (D20).

Every reading is a *raw reading*: text plus the model's own confidence and the box it came from. KARMA shows it
beside the student's ink for the examiner to confirm or correct; it is never a mark and never fills gaps.

* PPOCRv5   : official PaddlePaddle PP-OCRv5 server ONNX, text detector (DB) + recogniser (CTC), Apache-2.0.
* TexTellerLines: PP-OCRv5's detector boxes merged into lines, TexTeller 3 reads each line as LaTeX (maths reader;
              weights Apache-2.0 but trained on public HME test sets, so pilot only; OCR bake-off winner 2026-12-21).
All share the same detector, so a benchmark compares the readers, not the line finding.

Model files live in karma.paths.models_dir() (<KARMA_DATA_DIR>/models by default) and are
checked once per process against MANIFEST.tsv there (size + sha256) before a model is loaded.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from karma import paths

DATA = paths.data_dir()
MODELS_ROOT = paths.models_dir()
MODELS = MODELS_ROOT / "hwr"
MANIFEST = MODELS_ROOT / "MANIFEST.tsv"            # path  licence  sha256  bytes  url  (paths relative to models/)


class ModelFilesInvalid(RuntimeError):
    """A model file is missing or differs from MANIFEST.tsv. Callers degrade (ReadingUnavailable), never crash."""


def _manifest_rows(prefix: str) -> list[tuple[str, str, int]]:
    if not MANIFEST.is_file():
        return []
    rows = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines()[1:]:
        f = line.split("\t")
        if len(f) >= 4 and f[0].startswith(prefix.rstrip("/") + "/"):
            rows.append((f[0], f[2].lower(), int(f[3])))
    return rows


def check_files(prefix: str) -> str:
    """Cheap check (existence + size, no hashing) for health reports. Returns "" when fine, else the reason."""
    if not (MODELS_ROOT / prefix).is_dir():
        return f"model folder missing: {MODELS_ROOT / prefix}"
    for rel, _, size in _manifest_rows(prefix):
        p = MODELS_ROOT / rel
        if not p.is_file():
            return f"model file missing: {p}"
        if p.stat().st_size != size:
            return f"model file size differs from MANIFEST.tsv: {p}"
    return ""


_hash_ok: dict[tuple, bool] = {}                 # (path, size, mtime_ns, sha) -> matches; each file hashed once


def verify_model_files(prefix: str, required: bool = True) -> dict[str, str]:
    """Size + sha256 of every MANIFEST.tsv row under models/<prefix>/. Hashes once per process per unchanged file.
    required=True: no manifest rows is itself an error. Returns {relative path: sha256}."""
    rows = _manifest_rows(prefix)
    if not rows and required:
        raise ModelFilesInvalid(f"no MANIFEST.tsv rows for {prefix}/ in {MANIFEST}")
    for rel, sha, size in rows:
        p = MODELS_ROOT / rel
        if not p.is_file():
            raise ModelFilesInvalid(f"model file missing: {p}")
        st = p.stat()
        if st.st_size != size:
            raise ModelFilesInvalid(f"model file size {st.st_size} != {size} in MANIFEST.tsv: {p}")
        key = (str(p), st.st_size, st.st_mtime_ns, sha)
        if key not in _hash_ok:
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 22), b""):
                    h.update(chunk)
            _hash_ok[key] = h.hexdigest() == sha
        if not _hash_ok[key]:
            raise ModelFilesInvalid(f"model file sha256 differs from MANIFEST.tsv: {p}")
    return {rel: sha for rel, sha, _ in rows}


def refuse_unlisted_files(prefix: str) -> None:
    """A model folder may hold only files listed in MANIFEST.tsv: a planted extra file (config, tokenizer, code)
    would otherwise be read by the loader unchecked. Subfolders count as files inside them."""
    listed = {rel for rel, _, _ in _manifest_rows(prefix)}
    for p in sorted((MODELS_ROOT / prefix).rglob("*")):
        if p.is_file() and p.relative_to(MODELS_ROOT).as_posix() not in listed:
            raise ModelFilesInvalid(f"file not listed in MANIFEST.tsv: {p}")


@dataclass(frozen=True)
class Reading:
    text: str
    confidence: float                       # model's own score, 0..1; not a calibrated probability
    box: tuple[int, int, int, int]          # x0, y0, x1, y1 in page pixels
    min_conf: float | None = None           # lowest per-token probability (sequence readers only)


def _session(path: Path, threads: int):
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    return ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])


class _Detector:
    """PP-OCRv5 DB text detector. Settings copied from the model's own inference.yml."""

    def __init__(self, threads: int = 8) -> None:
        import yaml
        verify_model_files("hwr/PP-OCRv5_server_det_onnx", required=False)
        d = MODELS / "PP-OCRv5_server_det_onnx"
        cfg = yaml.safe_load((d / "inference.yml").read_text(encoding="utf-8"))
        ops = {list(o)[0]: list(o.values())[0] for o in cfg["PreProcess"]["transform_ops"]}
        self.resize_long = ops["DetResizeForTest"]["resize_long"]
        self.mean = np.array(ops["NormalizeImage"]["mean"], np.float32)
        self.std = np.array(ops["NormalizeImage"]["std"], np.float32)
        pp = cfg["PostProcess"]
        self.thresh, self.box_thresh, self.unclip = pp["thresh"], pp["box_thresh"], pp["unclip_ratio"]
        self.sess = _session(d / "inference.onnx", threads)

    def boxes(self, bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
        import cv2
        h, w = bgr.shape[:2]
        r = self.resize_long / max(h, w)
        nh, nw = max(32, int(round(h * r / 32)) * 32), max(32, int(round(w * r / 32)) * 32)
        x = cv2.resize(bgr, (nw, nh)).astype(np.float32) / 255.0
        x = ((x - self.mean) / self.std).transpose(2, 0, 1)[None]
        prob = self.sess.run(None, {self.sess.get_inputs()[0].name: x})[0][0, 0]
        mask = (prob > self.thresh).astype(np.uint8)
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        out = []
        for c in contours[:1000]:
            x0, y0, bw, bh = cv2.boundingRect(c)
            if min(bw, bh) < 3:
                continue
            region = np.zeros_like(mask); cv2.drawContours(region, [c], -1, 1, -1)
            if prob[region > 0].mean() < self.box_thresh:
                continue
            # expand like DB "unclip": offset distance = area * ratio / perimeter
            area, perim = cv2.contourArea(c), cv2.arcLength(c, True)
            dist = area * self.unclip / max(perim, 1)
            x1, y1 = x0 + bw + dist, y0 + bh + dist
            x0, y0 = x0 - dist, y0 - dist
            sx, sy = w / nw, h / nh
            out.append((max(0, int(x0 * sx)), max(0, int(y0 * sy)), min(w, int(x1 * sx)), min(h, int(y1 * sy))))
        return out                          # reading order is applied by _merge_lines


def _merge_lines(boxes, min_overlap: float = 0.25):
    """Group detector boxes into text lines: tallest boxes seed lines; a box joins the line it overlaps most when
    that vertical overlap is >= min_overlap of the box height (keeps superscripts and fraction parts with their
    line; a centre-in-span test split them off). Lines top-down, boxes left-right. (OCR bake-off, 2026-12-21.)"""
    lines: list[list] = []
    for b in sorted(boxes, key=lambda b: b[1] - b[3]):            # tallest first
        h = max(1, b[3] - b[1])
        best, best_ov = None, 0.0
        for ln in lines:
            y0, y1 = min(x[1] for x in ln), max(x[3] for x in ln)
            ov = (min(y1, b[3]) - max(y0, b[1])) / h
            if ov >= min_overlap and ov > best_ov:
                best, best_ov = ln, ov
        (best.append(b) if best is not None else lines.append([b]))
    return [sorted(ln, key=lambda b: b[0]) for ln in sorted(lines, key=lambda ln: min(x[1] for x in ln))]


def _union(line) -> tuple[int, int, int, int]:
    return (min(x[0] for x in line), min(x[1] for x in line), max(x[2] for x in line), max(x[3] for x in line))


def _ink(bgr: np.ndarray) -> np.ndarray:
    """1 where the pen wrote. The cut-off is relative to this page's own paper and pen darkness, so that the printed
    ruled lines, which are paler than the pen, are left out."""
    import cv2
    grey = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    paper, pen = float(np.median(grey)), float(np.percentile(grey, 1))
    return (grey < paper - max(40.0, 0.6 * (paper - pen))).astype(np.uint8)


def _has_bar(ink: np.ndarray, box) -> bool:
    """Is a fraction bar drawn along the top edge of this box? The bar is one unbroken pen stroke at least half as
    wide as the box, over its middle, that ends soon after it."""
    import cv2
    x0, y0, x1, y1 = (int(v) for v in box)
    h, w = max(1, y1 - y0), max(1, x1 - x0)
    left = max(0, x0 - 2 * h)
    band = ink[max(0, y0 - h // 3):y0 + h // 4, left:x1 + 2 * h]
    if band.size == 0:
        return False
    band = cv2.dilate(band, np.ones((max(3, h // 12), 1), np.uint8))                  # a hand-drawn bar slopes a little
    run = cv2.morphologyEx(band, cv2.MORPH_OPEN, np.ones((1, max(8, w // 4)), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(run)
    return any(left + x < x0 + w / 2 < left + x + cw and w / 2 <= cw < w + 3 * h and ch < h / 2
               for x, _, cw, ch, _ in stats[1:n])


def _join_fractions(ink: np.ndarray, lines):
    """Put the bottom of a fraction back on the line of its top. The detector boxes a handwritten 125/4 as two boxes
    that barely overlap, so _merge_lines returns them as two lines. A line joins the one above when all its boxes lie
    directly under that line and each has a fraction bar along its top edge."""
    out: list[list] = []
    for ln in lines:
        if out:
            ux0, _, ux1, uy1 = _union(out[-1])
            if all(ux0 <= (b[0] + b[2]) / 2 <= ux1 and b[1] - uy1 < (b[3] - b[1]) / 10 and _has_bar(ink, b) for b in ln):
                out[-1] = sorted(out[-1] + ln, key=lambda b: b[0])
                continue
        out.append(list(ln))
    return out


class PPOCRv5:
    name = "pp-ocrv5-server"
    files = ("hwr/PP-OCRv5_server_det_onnx", "hwr/PP-OCRv5_server_rec_onnx")      # under models/, for check_files

    def __init__(self, threads: int = 8) -> None:
        import yaml
        self.det = _Detector(threads)
        verify_model_files("hwr/PP-OCRv5_server_rec_onnx", required=False)
        d = MODELS / "PP-OCRv5_server_rec_onnx"
        cfg = yaml.safe_load((d / "inference.yml").read_text(encoding="utf-8"))
        ops = {list(o)[0]: list(o.values())[0] for o in cfg["PreProcess"]["transform_ops"]}
        self.h, self.max_w = ops["RecResizeImg"]["image_shape"][-2:]      # [C, H, W]
        self.chars = ["<blank>"] + list(cfg["PostProcess"]["character_dict"]) + [" "]
        self.sess = _session(d / "inference.onnx", threads)

    def _read_crop(self, crop: np.ndarray) -> tuple[str, float]:
        import cv2
        h, w = crop.shape[:2]
        nw = max(16, min(int(np.ceil(self.h * w / max(h, 1))), 3200))
        x = cv2.resize(crop, (nw, self.h)).astype(np.float32) / 255.0
        x = ((x - 0.5) / 0.5).transpose(2, 0, 1)[None]
        probs = self.sess.run(None, {self.sess.get_inputs()[0].name: x})[0][0]     # [T, C]
        idx, conf = probs.argmax(1), probs.max(1)
        text, scores, last = [], [], 0
        for i, c in zip(idx, conf):
            if i != last and i != 0 and i < len(self.chars):
                text.append(self.chars[i]); scores.append(float(c))
            last = i
        return "".join(text), (float(np.mean(scores)) if scores else 0.0)

    def read(self, bgr: np.ndarray) -> list[Reading]:
        out = []
        for line in _merge_lines(self.det.boxes(bgr)):
            for b in line:
                t, c = self._read_crop(bgr[b[1]:b[3], b[0]:b[2]])
                out.append(Reading(t if t.strip() else "", c if t.strip() else 0.0, b))   # blank boxes kept: a detected
        return out                          # mark the recogniser cannot read still bounds a maths line (TexTeller reads it)


# --------------------------------------------------------------------------------------------------------------
# TexTeller pre- and post-processing, ported from texteller 1.0.2 (https://github.com/OleehyO/TexTeller,
# texteller/constants.py, texteller/utils/image.py, texteller/utils/latex.py), Copyright OleehyO,
# licensed under the Apache License, Version 2.0 (http://www.apache.org/licenses/LICENSE-2.0). Changes: trimmed to
# what KARMA uses; an all-blank crop returns None instead of failing in Resize.
IMAGE_MEAN = 0.9545467
IMAGE_STD = 0.15394445
FIXED_IMG_SIZE = 448
IMG_CHANNELS = 1  # grayscale image


def _tt_trim_white_border(image: np.ndarray) -> np.ndarray:
    import cv2
    from collections import Counter
    if len(image.shape) != 3 or image.shape[2] != 3:
        raise ValueError("Image is not in RGB format or channel is not in third dimension")

    if image.dtype != np.uint8:
        raise ValueError(f"Image should stored in uint8")

    corners = [tuple(image[0, 0]), tuple(image[0, -1]), tuple(image[-1, 0]), tuple(image[-1, -1])]
    bg_color = Counter(corners).most_common(1)[0][0]
    bg_color_np = np.array(bg_color, dtype=np.uint8)

    h, w = image.shape[:2]
    bg = np.full((h, w, 3), bg_color_np, dtype=np.uint8)

    diff = cv2.absdiff(image, bg)
    mask = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)

    threshold = 15
    _, diff = cv2.threshold(mask, threshold, 255, cv2.THRESH_BINARY)

    x, y, w, h = cv2.boundingRect(diff)

    trimmed_image = image[y : y + h, x : x + w]

    return trimmed_image


def _tt_padding(images, required_size: int):
    from torchvision.transforms import v2
    images = [
        v2.functional.pad(
            img, padding=[0, 0, required_size - img.shape[2], required_size - img.shape[1]]
        )
        for img in images
    ]
    return images


def _tt_transform(rgb: np.ndarray):
    """One RGB uint8 crop -> [1, 448, 448] float tensor, or None if nothing is left after trimming the border."""
    import torch
    from torchvision.transforms import v2
    general_transform_pipeline = v2.Compose(
        [
            v2.ToImage(),
            v2.ToDtype(torch.uint8, scale=True),
            v2.Grayscale(),
            v2.Resize(
                size=FIXED_IMG_SIZE - 1,
                interpolation=v2.InterpolationMode.BICUBIC,
                max_size=FIXED_IMG_SIZE,
                antialias=True,
            ),
            v2.ToDtype(torch.float32, scale=True),  # Normalize expects float input
            v2.Normalize(mean=[IMAGE_MEAN], std=[IMAGE_STD]),
        ]
    )

    assert IMG_CHANNELS == 1, "Only support grayscale images for now"
    image = _tt_trim_white_border(rgb)
    if image.shape[0] < 1 or image.shape[1] < 1:
        return None
    return _tt_padding([general_transform_pipeline(image)], FIXED_IMG_SIZE)[0]


def _tt_change(input_str, old_inst, new_inst, old_surr_l, old_surr_r, new_surr_l, new_surr_r):
    result = ""
    i = 0
    n = len(input_str)

    while i < n:
        if input_str[i : i + len(old_inst)] == old_inst:
            # check if the old_inst is followed by old_surr_l
            start = i + len(old_inst)
        else:
            result += input_str[i]
            i += 1
            continue

        if start < n and input_str[start] == old_surr_l:
            # found an old_inst followed by old_surr_l, now look for the matching old_surr_r
            count = 1
            j = start + 1
            escaped = False
            while j < n and count > 0:
                if input_str[j] == "\\" and not escaped:
                    escaped = True
                    j += 1
                    continue
                if input_str[j] == old_surr_r and not escaped:
                    count -= 1
                    if count == 0:
                        break
                elif input_str[j] == old_surr_l and not escaped:
                    count += 1
                escaped = False
                j += 1

            if count == 0:
                assert j < n
                assert input_str[start] == old_surr_l
                assert input_str[j] == old_surr_r
                inner_content = input_str[start + 1 : j]
                # Replace the content with new pattern
                result += new_inst + new_surr_l + inner_content + new_surr_r
                i = j + 1
                continue
            else:
                assert count >= 1
                assert j == n
                result += new_inst + new_surr_l       # (upstream also prints an "unbalanced" warning here)
                i = start + 1
                continue
        else:
            result += input_str[i:start]
            i = start

    if old_inst != new_inst and (old_inst + old_surr_l) in result:
        return _tt_change(result, old_inst, new_inst, old_surr_l, old_surr_r, new_surr_l, new_surr_r)
    else:
        return result


def _tt_change_all(input_str, old_inst, new_inst, old_surr_l, old_surr_r, new_surr_l, new_surr_r):
    import re
    pos = [match.start() for match in re.finditer(re.escape(old_inst + old_surr_l), input_str)]
    res = list(input_str)
    for p in pos[::-1]:
        res[p:] = list(
            _tt_change(
                "".join(res[p:]), old_inst, new_inst, old_surr_l, old_surr_r, new_surr_l, new_surr_r
            )
        )
    res = "".join(res)
    return res


def _tt_remove_style(input_str: str) -> str:
    input_str = _tt_change_all(input_str, r"\bm", r" ", r"{", r"}", r"", r" ")
    input_str = _tt_change_all(input_str, r"\boldsymbol", r" ", r"{", r"}", r"", r" ")
    input_str = _tt_change_all(input_str, r"\textit", r" ", r"{", r"}", r"", r" ")
    input_str = _tt_change_all(input_str, r"\textbf", r" ", r"{", r"}", r"", r" ")
    input_str = _tt_change_all(input_str, r"\textbf", r" ", r"{", r"}", r"", r" ")
    input_str = _tt_change_all(input_str, r"\mathbf", r" ", r"{", r"}", r"", r" ")
    output_str = input_str.strip()
    return output_str


# texteller's format_latex (a tex-fmt port) only re-indents, wraps at spaces and puts \begin{ \end{ \item and
# sectioning commands on new lines; once a crop's output is collapsed to one line, that is a space before them.
_TT_SPLIT = r"(?<=\S)(?=\\begin\{|\\end\{|\\item(?:$|[^a-zA-Z])|\\(?:sub){0,2}section\*?\{|\\chapter\*?\{|\\part\*?\{)"


def _tt_one_line(latex: str) -> str:
    """remove_style -> format_latex -> add_newlines -> collapse whitespace, as the bake-off reference did."""
    import re
    s = re.sub(_TT_SPLIT, " ", _tt_remove_style(latex))
    s = re.sub(r"\s*(\\begin\{[^}]*\})\s*", r" \g<1> ", s)            # add_newlines, with " " for "\n"
    s = re.sub(r"\s*(\\end\{[^}]*\})\s*", r" \g<1> ", s)
    s = re.sub(r"\\\\(?!\n| )|\\\\ ", r"\\\\ ", s)
    return " ".join(s.split())


def _clean_up_tokenization(s: str) -> str:
    """transformers' clean_up_tokenization (TexTeller's tokenizer_config sets clean_up_tokenization_spaces)."""
    return (s.replace(" .", ".").replace(" ?", "?").replace(" !", "!").replace(" ,", ",").replace(" ' ", "'")
            .replace(" n't", "n't").replace(" 'm", "'m").replace(" 's", "'s").replace(" 've", "'ve")
            .replace(" 're", "'re"))


class TexTellerLines:
    """Maths reader: PP-OCRv5 detector boxes merged into lines (_merge_lines); TexTeller 3 reads each line -> LaTeX.

    Greedy decoding with a token cap; a line that hits the cap gets confidence 0 (runaway output). confidence = mean
    per-token max softmax probability, min_conf = the lowest one. Raw readings only, never marks."""

    files = ("TexTeller", "hwr/PP-OCRv5_server_det_onnx")
    MAX_NEW_TOKENS = 256           # longest bake-off line: 51 tokens; upstream allows 1024

    batch = 1                      # crops decoded together (KARMA_TEXTELLER_BATCH)

    def __init__(self, threads: int = 8, max_new_tokens: int = MAX_NEW_TOKENS, batch: int | None = None) -> None:
        shas = verify_model_files("TexTeller")                     # required: no rows = not verified = unavailable
        refuse_unlisted_files("TexTeller")
        import torch
        from tokenizers import Tokenizer
        from transformers import GenerationConfig, VisionEncoderDecoderModel
        d = MODELS_ROOT / "TexTeller"
        torch.set_num_threads(threads)
        self.threads, self._det = threads, None
        self.batch = max(1, int(batch or os.environ.get("KARMA_TEXTELLER_BATCH") or type(self).batch))
        self.tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self.model = VisionEncoderDecoderModel.from_pretrained(
            d, use_safetensors=True, local_files_only=True, trust_remote_code=False).eval()
        # token ids from the checkpoint's generation_config.json; decoding starts at <s> (0) as texteller 1.0.2 did
        self.gen = GenerationConfig(decoder_start_token_id=0, bos_token_id=0, eos_token_id=2, pad_token_id=1,
                                    num_beams=1, do_sample=False, use_cache=True, max_new_tokens=max_new_tokens,
                                    output_scores=True, return_dict_in_generate=True)
        self.name = f"texteller-3.0@{shas.get('TexTeller/model.safetensors', '')[:8]}"

    @staticmethod
    def _pixels(bgr_crop: np.ndarray):
        return None if bgr_crop.size == 0 else _tt_transform(np.ascontiguousarray(bgr_crop[:, :, ::-1]))

    def _read_batch(self, pxs: list) -> list[tuple[str, float, float]]:
        """Greedy-decode several [1, 448, 448] crops together. All crops have the same size, so the encoder needs no
        mask; the decoder starts every row at <s> and generate() pads rows that already ended with <pad>."""
        import torch
        with torch.inference_mode():
            g = self.model.generate(pixel_values=torch.stack(pxs), generation_config=self.gen)
            probs = (torch.stack([torch.softmax(s.float(), -1).amax(-1) for s in g.scores], 1).tolist()
                     if g.scores else [[] for _ in pxs])                                    # [rows][steps]
        eos, out = self.gen.eos_token_id, []
        for ids, p in zip(g.sequences.tolist(), probs):
            text = _tt_one_line(_clean_up_tokenization(self.tok.decode(ids, skip_special_tokens=True)))
            body = ids[1:]
            if eos not in body:                                       # token cap hit: do not trust any of it
                out.append((text, 0.0, 0.0))
                continue
            steps = p[:body.index(eos) + 1]                           # up to and including </s>
            out.append((text, sum(steps) / len(steps), min(steps)))
        return out

    def _read_crop(self, bgr_crop: np.ndarray) -> tuple[str, float, float]:
        px = self._pixels(bgr_crop)
        return ("", 0.0, 0.0) if px is None else self._read_batch([px])[0]

    def read_lines(self, bgr: np.ndarray, boxes) -> list[Reading]:
        """One Reading per line box (x0, y0, x1, y1), in the given order; text may be empty. Crops are decoded in
        batches of self.batch, grouped by width/height so a batch's rows end at similar lengths."""
        boxes = [tuple(int(v) for v in b) for b in boxes]
        pxs = [self._pixels(bgr[b[1]:b[3], b[0]:b[2]]) for b in boxes]
        res: list[tuple[str, float, float]] = [("", 0.0, 0.0)] * len(boxes)
        todo = sorted((i for i, p in enumerate(pxs) if p is not None),
                      key=lambda i: (boxes[i][2] - boxes[i][0]) / max(1, boxes[i][3] - boxes[i][1]))
        for k in range(0, len(todo), self.batch):
            idx = todo[k:k + self.batch]
            for i, r in zip(idx, self._read_batch([pxs[i] for i in idx])):
                res[i] = r
        return [Reading(t, c, b, low) for b, (t, c, low) in zip(boxes, res)]

    def read(self, bgr: np.ndarray) -> list[Reading]:
        if self._det is None:
            self._det = _Detector(self.threads)
        lines = [_union(ln) for ln in _join_fractions(_ink(bgr), _merge_lines(self._det.boxes(bgr)))]
        return [r for r in self.read_lines(bgr, lines) if r.text.strip()]


RECOGNISERS = {"ppocr": PPOCRv5, "texteller": TexTellerLines}


def page_text(readings: list[Reading]) -> str:
    """Join readings into lines (same line = vertical overlap) for page-level CER/WER."""
    readings = [r for r in readings if r.text.strip()]
    lines = _merge_lines([r.box for r in readings])
    by_box = {r.box: r.text for r in readings}
    return "\n".join(" ".join(by_box[b] for b in ln) for ln in lines)
