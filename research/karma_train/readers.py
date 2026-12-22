"""Handwriting readers using the pretrained weights in weights/pretrained (no training here).

* PPOCR   : PP-OCRv5 server detector (DB) + recogniser (CTC), ONNX. Ported from D:\\karma\\karma_ml\\hwr\\recognizers.py
            (KARMA repo), with paths pointed at this project's weights folder.
* TrOCR   : microsoft/trocr-{small,base}-handwritten, reads each detected text line.
Lines are found with the PP-OCRv5 detector for both readers.
"""
import numpy as np

from . import config as C


def _session(path, threads):
    import onnxruntime as ort
    so = ort.SessionOptions(); so.intra_op_num_threads = threads
    return ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])


def _ops(cfg):
    return {list(o)[0]: list(o.values())[0] for o in cfg["PreProcess"]["transform_ops"]}


class Detector:
    def __init__(self, threads=6):
        import yaml
        cfg = yaml.safe_load((C.PPOCR_DET / "inference.yml").read_text(encoding="utf-8"))
        ops = _ops(cfg)
        self.resize_long = ops["DetResizeForTest"]["resize_long"]
        self.mean = np.array(ops["NormalizeImage"]["mean"], np.float32)
        self.std = np.array(ops["NormalizeImage"]["std"], np.float32)
        pp = cfg["PostProcess"]
        self.thresh, self.box_thresh, self.unclip = pp["thresh"], pp["box_thresh"], pp["unclip_ratio"]
        self.sess = _session(C.PPOCR_DET / "inference.onnx", threads)

    def boxes(self, bgr):
        import cv2
        h, w = bgr.shape[:2]
        r = min(self.resize_long / max(h, w), 2.0)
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
            area, perim = cv2.contourArea(c), cv2.arcLength(c, True)
            dist = area * self.unclip / max(perim, 1)
            sx, sy = w / nw, h / nh
            out.append((max(0, int((x0 - dist) * sx)), max(0, int((y0 - dist) * sy)),
                        min(w, int((x0 + bw + dist) * sx)), min(h, int((y0 + bh + dist) * sy))))
        return out


def merge_lines(boxes, min_overlap=0.25):
    lines = []
    for b in sorted(boxes, key=lambda b: b[1] - b[3]):
        h = max(1, b[3] - b[1]); best, best_ov = None, 0.0
        for ln in lines:
            y0, y1 = min(x[1] for x in ln), max(x[3] for x in ln)
            ov = (min(y1, b[3]) - max(y0, b[1])) / h
            if ov >= min_overlap and ov > best_ov:
                best, best_ov = ln, ov
        (best.append(b) if best is not None else lines.append([b]))
    return [sorted(ln, key=lambda b: b[0]) for ln in sorted(lines, key=lambda ln: min(x[1] for x in ln))]


def union(line):
    return (min(x[0] for x in line), min(x[1] for x in line), max(x[2] for x in line), max(x[3] for x in line))


class PPOCR:
    name = "ppocrv5"

    def __init__(self, threads=6, detector=None):
        import yaml
        self.det = detector or Detector(threads)
        cfg = yaml.safe_load((C.PPOCR_REC / "inference.yml").read_text(encoding="utf-8"))
        self.h = _ops(cfg)["RecResizeImg"]["image_shape"][-2]
        self.chars = ["<blank>"] + list(cfg["PostProcess"]["character_dict"]) + [" "]
        self.sess = _session(C.PPOCR_REC / "inference.onnx", threads)

    def read_crop(self, crop):
        import cv2
        h, w = crop.shape[:2]
        if h < 4 or w < 4:
            return "", 0.0
        nw = max(16, min(int(np.ceil(self.h * w / max(h, 1))), 3200))
        x = cv2.resize(crop, (nw, self.h)).astype(np.float32) / 255.0
        x = ((x - 0.5) / 0.5).transpose(2, 0, 1)[None]
        probs = self.sess.run(None, {self.sess.get_inputs()[0].name: x})[0][0]
        idx, conf = probs.argmax(1), probs.max(1)
        text, scores, last = [], [], 0
        for i, c in zip(idx, conf):
            if i != last and i != 0 and i < len(self.chars):
                text.append(self.chars[i]); scores.append(float(c))
            last = i
        return "".join(text), (float(np.mean(scores)) if scores else 0.0)

    def read(self, bgr):
        """-> (text, mean confidence). Lines joined with newlines, boxes in a line with spaces."""
        lines, confs = [], []
        for ln in merge_lines(self.det.boxes(bgr)):
            parts = []
            for b in ln:
                t, c = self.read_crop(bgr[b[1]:b[3], b[0]:b[2]])
                if t.strip():
                    parts.append(t); confs.append(c)
            if parts:
                lines.append(" ".join(parts))
        return "\n".join(lines), (float(np.mean(confs)) if confs else 0.0)


class TrOCR:
    def __init__(self, size="small", threads=6, detector=None):
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        torch.set_num_threads(threads)
        d = C.TROCR_SMALL if size == "small" else C.TROCR_BASE
        self.name = f"trocr-{size}"
        self.proc = TrOCRProcessor.from_pretrained(d, local_files_only=True)
        self.model = VisionEncoderDecoderModel.from_pretrained(d, local_files_only=True).eval()
        self.det = detector or Detector(threads)

    def read_lines(self, rgb_crops):
        import torch
        if not rgb_crops:
            return []
        px = self.proc(images=rgb_crops, return_tensors="pt").pixel_values
        with torch.inference_mode():
            ids = self.model.generate(px, max_new_tokens=64, num_beams=1)
        return self.proc.batch_decode(ids, skip_special_tokens=True)

    def read(self, bgr):
        from PIL import Image
        lines = [union(ln) for ln in merge_lines(self.det.boxes(bgr))]
        crops = [Image.fromarray(bgr[y0:y1, x0:x1, ::-1]) for x0, y0, x1, y1 in lines if y1 - y0 > 6 and x1 - x0 > 6]
        return "\n".join(t for t in self.read_lines(crops) if t.strip())
