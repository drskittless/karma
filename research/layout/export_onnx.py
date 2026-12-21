"""Export a trained layout checkpoint to ONNX, build a static INT8 copy, and compare both on the same val images.

Report p.9: keep FP32 wherever INT8 regresses. Both are scored by train_doclaynet.evaluate on identical inputs.
Usage: python -m research.layout.export_onnx --ckpt <KARMA_DATA_DIR>/runs/layout/ssdlite320/epoch3.pt --val-limit 500
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from onnxruntime.quantization import CalibrationDataReader, QuantType, quantize_static

from research.layout.train_doclaynet import DocLayNet, build_model, collate, evaluate


class OrtDetector:
    """Makes an ONNX session look like the torch model for evaluate(): list[img] -> list[dict]."""

    def __init__(self, path: Path, threads: int) -> None:
        so = ort.SessionOptions(); so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name

    def eval(self):
        return self

    def __call__(self, imgs):
        outs = []
        for img in imgs:
            b, s, l = self.sess.run(None, {self.inp: img.numpy()})
            outs.append({"boxes": torch.from_numpy(b), "scores": torch.from_numpy(s), "labels": torch.from_numpy(l)})
        return outs


class Calib(CalibrationDataReader):
    def __init__(self, ds, name: str, n: int) -> None:
        self.it = (img for i, (img, _) in zip(range(n), ds))
        self.name = name

    def get_next(self):
        img = next(self.it, None)
        return None if img is None else {self.name: img.numpy()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--val-limit", type=int, default=500)
    ap.add_argument("--calib", type=int, default=200)
    ap.add_argument("--threads", type=int, default=4)
    a = ap.parse_args()

    ck = torch.load(a.ckpt, map_location="cpu")
    size = ck["size"]
    model = build_model(size)
    model.load_state_dict(ck["model"])
    model.eval()
    out = Path(a.ckpt).with_suffix("")
    fp32, int8 = out.with_name(out.name + "_fp32.onnx"), out.with_name(out.name + "_int8.onnx")

    torch.onnx.export(model, ([torch.rand(3, size, size)],), str(fp32), opset_version=17, dynamo=False,
                      input_names=["image"], output_names=["boxes", "scores", "labels"])
    quantize_static(str(fp32), str(int8), Calib(DocLayNet("train", size, a.calib, shuffle=True, seed=1), "image", a.calib),
                    weight_type=QuantType.QInt8, activation_type=QuantType.QUInt8)

    loader = torch.utils.data.DataLoader(DocLayNet("val", size, a.val_limit, shuffle=False), batch_size=8, collate_fn=collate)
    report = {}
    for name, path in (("fp32", fp32), ("int8", int8)):
        r = evaluate(OrtDetector(path, a.threads), loader)
        report[name] = {"mAP": r["mAP"], "mAP50": r["mAP50"], "ms_per_img": round(1000 * r["inference_s_per_img"], 1),
                        "file_mb": round(path.stat().st_size / 2**20, 1), "per_class_AP": r["per_class_AP"]}
    report["delta_mAP_int8_minus_fp32"] = report["int8"]["mAP"] - report["fp32"]["mAP"]
    (out.parent / "onnx_compare.json").write_text(json.dumps(report, indent=1))
    print(json.dumps({k: (v if not isinstance(v, dict) else {kk: vv for kk, vv in v.items() if kk != "per_class_AP"})
                      for k, v in report.items()}, indent=1))


if __name__ == "__main__":
    main()
