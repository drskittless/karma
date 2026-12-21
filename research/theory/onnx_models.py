"""ONNX Runtime CPU implementations of the Embedder and NLIModel protocols in research.theory.scoring_theory.

Input names and label order are read from the model files, not assumed:
  all-MiniLM-L6-v2:      inputs input_ids, attention_mask, token_type_ids -> last_hidden_state (mean-pooled)
  nli-deberta-v3-xsmall: inputs input_ids, attention_mask -> logits; id2label from config.json
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Sequence

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from karma import paths

MODELS = paths.models_dir()


def _tokenizer(path: Path, max_len: int):
    """Truncate to max_len and pad to the longest in the batch. Works with tokenizers 0.x and 1.x:
    transformers pins 0.x, while 1.x replaced enable_* with properties plus compile()."""
    tk = Tokenizer.from_file(str(path))
    if hasattr(tk, "enable_truncation"):                                    # tokenizers 0.x
        pad = tk.padding or {}
        pad_token = pad.get("pad_token", "[PAD]")
        pad_id = tk.token_to_id(pad_token)
        if pad_id is None:
            raise ValueError(f"{path}: pad token {pad_token!r} not in vocabulary")
        tk.enable_truncation(max_length=max_len)
        tk.enable_padding(pad_id=pad_id, pad_token=pad_token)
        return tk
    from tokenizers import Padding, Truncation                              # tokenizers 1.x
    pad_token = tk.padding.pad_token if tk.padding is not None else "[PAD]"
    pad_id = tk.compile().token_to_id(pad_token)
    if pad_id is None:
        raise ValueError(f"{path}: pad token {pad_token!r} not in vocabulary")
    tk.truncation = Truncation(max_length=max_len)
    tk.padding = Padding(pad_id=pad_id, pad_token=pad_token, length=None)
    return tk.compile()


def _session(path: Path, threads: int) -> ort.InferenceSession:
    so = ort.SessionOptions()
    so.intra_op_num_threads = threads
    return ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])


def _feed(sess: ort.InferenceSession, enc) -> dict[str, np.ndarray]:
    arrays = {"input_ids": np.array([e.ids for e in enc], dtype=np.int64),
              "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
              "token_type_ids": np.array([e.type_ids for e in enc], dtype=np.int64)}
    return {i.name: arrays[i.name] for i in sess.get_inputs()}


class MiniLMEmbedder:
    def __init__(self, model_file: str = "model.onnx", threads: int = 4, max_len: int = 256) -> None:
        d = MODELS / "all-MiniLM-L6-v2"
        self.version = f"all-MiniLM-L6-v2/{model_file}"
        self.tok = _tokenizer(d / "tokenizer.json", max_len)
        self.sess = _session(d / "onnx" / model_file, threads)

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        enc = self.tok.encode_batch(list(texts))
        feed = _feed(self.sess, enc)
        hidden = self.sess.run(None, feed)[0]
        mask = feed["attention_mask"][..., None].astype(np.float32)
        v = (hidden * mask).sum(1) / np.clip(mask.sum(1), 1e-9, None)
        return v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-12, None)


class DebertaNLI:
    def __init__(self, model_file: str = "model.onnx", threads: int = 4, max_len: int = 256) -> None:
        d = MODELS / "nli-deberta-v3-xsmall"
        self.version = f"nli-deberta-v3-xsmall/{model_file}"
        self.tok = _tokenizer(d / "tokenizer.json", max_len)
        self.sess = _session(d / "onnx" / model_file, threads)
        id2label = json.loads((d / "config.json").read_text())["id2label"]
        self.labels = [id2label[str(i)] for i in range(len(id2label))]

    def predict(self, pairs: Sequence[tuple[str, str]]) -> list[dict[str, float]]:
        enc = self.tok.encode_batch([(p, h) for p, h in pairs])
        logits = self.sess.run(None, _feed(self.sess, enc))[0]
        e = np.exp(logits - logits.max(1, keepdims=True))
        probs = e / e.sum(1, keepdims=True)
        return [dict(zip(self.labels, map(float, row))) for row in probs]
