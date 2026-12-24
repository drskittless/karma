"""Features comparing a handwriting reading with the marking scheme's expected answer.
Used by train_matcher.py and predict.py (must stay identical between the two)."""
import re

import numpy as np
from rapidfuzz import fuzz

from . import config as C

FEATURES = ["pp_partial", "pp_tset", "tr_partial", "tr_tset", "best_partial", "best_tset",
            "num_jacc", "num_exp_hit", "opt_hit", "opt_other", "is_option", "cos_minilm",
            "len_ratio", "pp_conf", "empty"]

_NUM = re.compile(r"-?\d+(?:[.,/]\d+)?")


def norm(s):
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def option_letter(expected):
    m = re.fullmatch(r"\(?\s*([a-d])\s*\)?[.)]?", norm(expected))
    return m.group(1) if m else None


def letters_in(reading):
    t = norm(reading)
    return set(re.findall(r"(?:^|[\s(])([a-d])(?=$|[\s).,:])", t))


class MiniLM:
    def __init__(self, threads=4):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.tok = Tokenizer.from_file(str(C.MINILM / "tokenizer.json"))
        self.tok.enable_truncation(256); self.tok.enable_padding()
        so = ort.SessionOptions(); so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(C.MINILM / "onnx" / "model.onnx"), so,
                                         providers=["CPUExecutionProvider"])
        self.inputs = [i.name for i in self.sess.get_inputs()]

    def embed(self, texts, batch=32):
        """Unit-normalised mean-pooled embeddings, `batch` texts at a time (all at once ran out of memory)."""
        texts = list(texts)
        if not texts:
            return np.zeros((0, 384), np.float32)
        return np.concatenate([self._embed(texts[i:i + batch]) for i in range(0, len(texts), batch)])

    def _embed(self, texts):
        enc = self.tok.encode_batch([t or " " for t in texts])
        ids = np.array([e.ids for e in enc], np.int64); mask = np.array([e.attention_mask for e in enc], np.int64)
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.zeros_like(ids)
        h = self.sess.run(None, feed)[0]
        v = (h * mask[..., None]).sum(1) / np.maximum(mask.sum(1, keepdims=True), 1)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def featurize(expected, match_type, pp, tr, pp_conf, cos):
    e, p, t = norm(expected), norm(pp), norm(tr)
    best = p if len(p) >= len(t) else t
    f = {
        "pp_partial": fuzz.partial_ratio(e, p) / 100 if e and p else 0.0,
        "pp_tset": fuzz.token_set_ratio(e, p) / 100 if e and p else 0.0,
        "tr_partial": fuzz.partial_ratio(e, t) / 100 if e and t else 0.0,
        "tr_tset": fuzz.token_set_ratio(e, t) / 100 if e and t else 0.0,
    }
    f["best_partial"] = max(f["pp_partial"], f["tr_partial"])
    f["best_tset"] = max(f["pp_tset"], f["tr_tset"])
    ne, nr = set(_NUM.findall(e)), set(_NUM.findall(p + " " + t))
    f["num_jacc"] = len(ne & nr) / len(ne | nr) if ne | nr else 0.0
    f["num_exp_hit"] = len(ne & nr) / len(ne) if ne else 0.0
    opt = option_letter(expected)
    seen = letters_in(pp) | letters_in(tr)
    f["is_option"] = float(opt is not None or (match_type or "").lower() == "option")
    f["opt_hit"] = float(opt is not None and opt in seen)
    f["opt_other"] = float(opt is not None and bool(seen - {opt}))
    f["cos_minilm"] = float(cos)
    f["len_ratio"] = min(len(best), max(len(e), 1) * 4) / max(len(e), 1) / 4
    f["pp_conf"] = float(pp_conf)
    f["empty"] = float(not p and not t)
    return [f[k] for k in FEATURES]
