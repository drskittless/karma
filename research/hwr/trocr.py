"""TrOCR line reader (benchmark only; weights fine-tuned on non-commercial IAM). Not registered in RECOGNISERS."""
from __future__ import annotations

import numpy as np

from karma_ml.hwr.recognizers import MODELS, Reading, _Detector, _merge_lines, _union


class TrOCRLines:
    name = "trocr-base-handwritten"
    files = ("hwr/PP-OCRv5_server_det_onnx", "hwr/trocr-base-handwritten")

    def __init__(self, threads: int = 8) -> None:
        import torch
        from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        torch.set_num_threads(threads)
        d = MODELS / "trocr-base-handwritten"
        self.det = _Detector(threads)
        self.proc = TrOCRProcessor.from_pretrained(d)
        self.model = VisionEncoderDecoderModel.from_pretrained(d).eval()

    def read(self, bgr: np.ndarray) -> list[Reading]:
        import torch
        from PIL import Image
        out = []
        for line in _merge_lines(self.det.boxes(bgr)):
            # TrOCR is trained on whole text lines: read the line's full extent in one pass
            b = _union(line)
            crop = Image.fromarray(bgr[b[1]:b[3], b[0]:b[2], ::-1])
            px = self.proc(images=crop, return_tensors="pt").pixel_values
            with torch.no_grad():
                g = self.model.generate(px, max_new_tokens=64, output_scores=True, return_dict_in_generate=True)
            text = self.proc.batch_decode(g.sequences, skip_special_tokens=True)[0]
            steps = [torch.softmax(s[0], -1).max().item() for s in g.scores]
            if text.strip():
                out.append(Reading(text, float(np.mean(steps)) if steps else 0.0, b))
        return out
