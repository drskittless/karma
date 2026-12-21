"""OCR bake-off candidates. Each exposes load() and read(png_path) -> (lines, raw).

lines: [{"text": str, "conf": float|None, "bbox": [x0, y0, x1, y1]|None}] top-to-bottom. raw: full model output.
Evaluation only: readings are raw model text, never marks. Model files live under karma.paths.models_dir() (MANIFEST_bakeoff.tsv).
"""
from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

from karma import paths

DATA = paths.data_dir()
MODELS = paths.models_dir()
LLAMA_DIR = Path(os.environ.get("KARMA_LLAMA_CPP") or Path(__file__).resolve().parents[2].parent / "tools" / "llama.cpp")

QWEN_PROMPT = ("Transcribe the handwriting on this page exactly as written, one output line per handwritten line, "
               "top to bottom. Write mathematics in LaTeX. Do not correct mistakes, do not solve or simplify anything, "
               "do not add any text that is not on the page.")
MAX_NEW_TOKENS = 1024


def _split(raw: str) -> list[dict]:
    return [{"text": t.strip(), "conf": None, "bbox": None} for t in raw.splitlines() if t.strip()]


def _union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


from karma_ml.hwr.recognizers import _merge_lines  # noqa: E402  (moved to recognizers in T029)


class PPOCR5:
    """Existing KARMA PP-OCRv5 server det + rec (karma_ml.hwr.recognizers). Boxes on one line are joined."""

    def __init__(self, threads: int) -> None:
        self.threads = threads

    def load(self) -> dict:
        from karma_ml.hwr import recognizers as r
        self.r = r
        self.model = r.PPOCRv5(self.threads)
        return {"models": str(r.MODELS), "det": "PP-OCRv5_server_det_onnx", "rec": "PP-OCRv5_server_rec_onnx",
                "line_conf": "mean of per-box recogniser scores (mean per-char max prob)"}

    def read(self, png: Path):
        import cv2
        bgr = cv2.imread(str(png), cv2.IMREAD_COLOR)
        readings = [x for x in self.model.read(bgr) if x.text.strip()]
        by_box = {x.box: x for x in readings}
        lines = []
        for ln in _merge_lines([x.box for x in readings]):
            rs = [by_box[b] for b in ln]
            lines.append({"text": " ".join(x.text for x in rs), "conf": sum(x.confidence for x in rs) / len(rs),
                          "bbox": _union(ln)})
        raw = json.dumps([{"text": x.text, "conf": x.confidence, "bbox": list(x.box)} for x in readings])
        return lines, raw


class PaddleOCRVL:
    """PaddleOCR-VL-1.6 whole page, transformers (native class, no remote code), CPU float32, greedy, task 'OCR:'."""

    def __init__(self, threads: int) -> None:
        self.threads = threads

    def load(self) -> dict:
        import torch
        import transformers
        from transformers import AutoModelForImageTextToText, AutoProcessor
        d = MODELS / "PaddleOCR-VL-1.6"
        self.torch = torch
        self.model = AutoModelForImageTextToText.from_pretrained(d, dtype=torch.float32, trust_remote_code=False).eval()
        self.proc = AutoProcessor.from_pretrained(d, trust_remote_code=False)
        self.max_pixels = 1280 * 28 * 28            # README default for non-spotting tasks
        return {"model": str(d), "transformers": transformers.__version__, "torch": torch.__version__,
                "dtype": "float32", "prompt": "OCR:", "max_pixels": self.max_pixels,
                "max_new_tokens": MAX_NEW_TOKENS, "decoding": "greedy", "use_cache": True,
                "remote_code": False}

    def read(self, png: Path):
        from PIL import Image
        img = Image.open(png).convert("RGB")
        msgs = [{"role": "user", "content": [{"type": "image", "image": img}, {"type": "text", "text": "OCR:"}]}]
        inputs = self.proc.apply_chat_template(
            msgs, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt",
            images_kwargs={"size": {"shortest_edge": self.proc.image_processor.size.shortest_edge,   # = min_pixels
                                    "longest_edge": self.max_pixels}})
        with self.torch.inference_mode():
            # the repo's generation_config.json sets use_cache=false (23x slower decode on CPU); same greedy output
            out = self.model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False, use_cache=True)
        raw = self.proc.decode(out[0][inputs["input_ids"].shape[-1]:], skip_special_tokens=True)
        return _split(raw), raw


class Qwen3VL4B:
    """Qwen3-VL-4B-Instruct Q4_K_M GGUF + F16 mmproj via llama-server (child process), temperature 0."""

    GGUF = MODELS / "qwen3-vl-4b" / "Qwen3VL-4B-Instruct-Q4_K_M.gguf"
    MMPROJ = MODELS / "qwen3-vl-4b" / "mmproj-Qwen3VL-4B-Instruct-F16.gguf"

    def __init__(self, threads: int) -> None:
        self.threads = threads
        self.proc = None

    def load(self) -> dict:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]
        self.log = open(os.environ.get("TEMP", ".") + f"/llama_server_{self.port}.log", "w")
        cmd = [str(LLAMA_DIR / "llama-server.exe"), "-m", str(self.GGUF), "--mmproj", str(self.MMPROJ),
               "-t", str(self.threads), "-tb", str(self.threads), "-c", "8192", "--host", "127.0.0.1",
               "--port", str(self.port), "--no-webui", "-np", "1"]
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(600):
            if self.proc.poll() is not None:
                raise RuntimeError(f"llama-server exited {self.proc.returncode}; see {self.log.name}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError("llama-server did not become healthy")
        ver = subprocess.run([str(LLAMA_DIR / "llama-server.exe"), "--version"], capture_output=True, text=True)
        return {"llama_cpp": (ver.stdout + ver.stderr).strip().splitlines()[0], "gguf": str(self.GGUF),
                "mmproj": str(self.MMPROJ), "cmd": cmd, "prompt": QWEN_PROMPT, "temperature": 0, "top_k": 1,
                "max_tokens": MAX_NEW_TOKENS, "image_tokens": "llama.cpp default for this mmproj"}

    def read(self, png: Path):
        b64 = base64.b64encode(png.read_bytes()).decode()
        body = {"messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    {"type": "text", "text": QWEN_PROMPT}]}],
                "temperature": 0, "top_k": 1, "seed": 0, "max_tokens": MAX_NEW_TOKENS, "stream": False}
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/v1/chat/completions",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3600) as r:
            resp = json.load(r)
        raw = resp["choices"][0]["message"]["content"] or ""
        self.last_timings = resp.get("timings")
        return _split(raw), raw

    def close(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(20)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class PPOCR5TexTeller:
    """PP-OCRv5 detector boxes merged per text line; each line crop read by TexTeller 3 -> LaTeX.

    Runs in BAKEOFF_ENV_TT (texteller pins transformers==4.47, which conflicts with PaddleOCR-VL's transformers>=5).
    """

    def __init__(self, threads: int) -> None:
        self.threads = threads

    def load(self) -> dict:
        import texteller
        import torch
        import transformers
        from texteller import load_model, load_tokenizer
        from karma_ml.hwr import recognizers as r
        self.r = r
        self.det = r._Detector(self.threads)
        d = MODELS / "TexTeller"
        self.model = load_model(str(d), use_onnx=False)
        self.tok = load_tokenizer(str(d))
        self.torch = torch
        from importlib.metadata import version
        return {"det": "PP-OCRv5_server_det_onnx", "texteller_model": str(d), "texteller": version("texteller"),
                "transformers": transformers.__version__, "torch": torch.__version__, "decoding": "greedy (num_beams=1)",
                "out_format": "latex", "use_cache": True,
                "line_grouping": "_merge_lines (vertical overlap >= 25% of box height)",
                "conf": "mean per-token max softmax prob (greedy)"}

    def read(self, png: Path):
        import cv2
        bgr = cv2.imread(str(png), cv2.IMREAD_COLOR)
        lines, raws = [], []
        for ln in _merge_lines(self.det.boxes(bgr)):
            b = _union(ln)
            text, conf = self._read_crop(bgr[b[1]:b[3], b[0]:b[2]])
            raws.append(text)
            if text.strip():
                lines.append({"text": text.strip(), "conf": conf, "bbox": b})
        return lines, "\n".join(raws)

    def _read_crop(self, crop, img2latex=None):
        # Same steps as texteller.api.img2latex(out_format="latex", num_beams=1) but keeps per-token scores.
        from texteller.api import format_latex
        from texteller.constants import MAX_TOKEN_SIZE
        from texteller.utils import add_newlines, remove_style, transform
        px = self.torch.stack(transform([crop[:, :, ::-1].copy()]))           # BGR -> RGB
        with self.torch.inference_mode():
            g = self.model.generate(px, max_new_tokens=MAX_TOKEN_SIZE, num_beams=1, do_sample=False,
                                    pad_token_id=self.tok.pad_token_id, eos_token_id=self.tok.eos_token_id,
                                    bos_token_id=self.tok.bos_token_id, output_scores=True, use_cache=True,
                                    return_dict_in_generate=True)
        text = self.tok.decode(g.sequences[0], skip_special_tokens=True)
        text = " ".join(add_newlines(format_latex(remove_style(text))).split())   # one line per crop
        steps = [self.torch.softmax(s[0], -1).max().item() for s in g.scores]
        return text, (sum(steps) / len(steps) if steps else None)


class KarmaIntegrated:
    """KARMA's own maths path (karma_web.processing._maths_pass): PP-OCRv5 lines via the KARMA recogniser (as stored
    in DocumentPage.lines), content_boxes filtering, _merge_lines, TexTellerLines.read_lines. text = LaTeX, conf =
    mean token prob; min_conf and the try_linear result ride along in extra fields. filtered=False reads every
    merged PP-OCR line (no header/question-column filtering) for comparison."""

    filtered = True

    def __init__(self, threads: int) -> None:
        self.threads = threads

    def load(self) -> dict:
        from karma_ml.hwr import recognizers as r
        self.r = r
        self.ppocr = r.PPOCRv5(self.threads)
        self.tt = r.TexTellerLines(self.threads)
        self.dropped = 0
        return {"path": "PPOCRv5.read -> content_boxes -> _merge_lines -> TexTellerLines.read_lines",
                "content_filter": self.filtered, "texteller": self.tt.name,
                "max_new_tokens": self.tt.MAX_NEW_TOKENS, "batch": self.tt.batch}

    def read(self, png: Path):
        import cv2
        from types import SimpleNamespace
        from karma.scoring.latex import try_linear
        from karma_web.processing import content_boxes
        bgr = cv2.imread(str(png), cv2.IMREAD_COLOR)
        H, W = bgr.shape[:2]
        readings = self.ppocr.read(bgr)
        if self.filtered:
            page = SimpleNamespace(markers=None, lines=[
                {"text": x.text, "box": [x.box[0] / W, x.box[1] / H, (x.box[2] - x.box[0]) / W,
                                         (x.box[3] - x.box[1]) / H]} for x in readings])
            boxes = content_boxes(page, None)
            px = [(int(x * W), int(y * H), int(round((x + w) * W)), int(round((y + h) * H))) for x, y, w, h in boxes]
        else:
            px = [x.box for x in readings]
        merged = [self.r._union(ln) for ln in self.r._merge_lines(px)]
        all_merged = len(self.r._merge_lines([x.box for x in readings]))
        self.dropped_last = all_merged - len(merged)
        out = self.tt.read_lines(bgr, merged) if merged else []
        lines = []
        for rd in out:
            if rd.text.strip():
                lines.append({"text": rd.text, "conf": float(rd.confidence), "bbox": list(rd.box),
                              "min_conf": None if rd.min_conf is None else float(rd.min_conf),
                              "linear": try_linear(rd.text)})
        return lines, json.dumps({"merged_all": all_merged, "merged_read": len(merged)})


class KarmaIntegratedUnfiltered(KarmaIntegrated):
    filtered = False


CANDIDATES = {"ppocr5": PPOCR5, "paddleocr_vl": PaddleOCRVL, "qwen3vl4b": Qwen3VL4B,
              "ppocr5_texteller": PPOCR5TexTeller, "karma_integrated": KarmaIntegrated,
              "karma_integrated_unfiltered": KarmaIntegratedUnfiltered}
