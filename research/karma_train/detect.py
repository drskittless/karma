"""Two-stage detection used by prediction and evaluation: answer regions on the page, then evidence in each region.
Pages must already have examiner ink masked (preprocess.mask_examiner_ink)."""
import numpy as np
import torch
import torchvision

from . import config as C
from .train_detector import build_model, task_dir


def load(task, threads):
    torch.set_num_threads(threads)
    ck = torch.load(task_dir(task) / "best.pt", map_location="cpu", weights_only=False)
    m = build_model(task, coco=False); m.load_state_dict(ck["model"]); return m.eval()


@torch.inference_mode()
def _run(model, rgb, thr):
    o = model([torch.from_numpy(np.ascontiguousarray(rgb)).permute(2, 0, 1).float() / 255])[0]
    k = o["scores"] >= thr
    return o["boxes"][k].numpy(), o["scores"][k].numpy()


def region_crop(xyxy, w, h, pad=C.REGION_PAD):
    """Padded crop of an answer region, clipped to the page (same rule as training)."""
    x0, y0, x1, y1 = xyxy
    return max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)


def two_stage(region_model, evidence_model, rgb, region_thr=0.5, evidence_thr=0.3, pad=C.REGION_PAD):
    """-> regions [(xyxy, score)], evidence [(xyxy, score, region index)] in page pixels, reading order."""
    h, w = rgb.shape[:2]
    rb, rs = _run(region_model, rgb, region_thr)
    order = np.lexsort((rb[:, 0], rb[:, 1])) if len(rb) else []
    regions = [([int(v) for v in rb[i]], float(rs[i])) for i in order]
    ev_boxes, ev_scores, ev_reg = [], [], []
    for ri, (xyxy, _) in enumerate(regions):
        cx0, cy0, cx1, cy1 = region_crop(xyxy, w, h, pad)
        if cx1 - cx0 < 16 or cy1 - cy0 < 16:
            continue
        eb, es = _run(evidence_model, rgb[cy0:cy1, cx0:cx1], evidence_thr)
        for b, s in zip(eb, es):
            ev_boxes.append([b[0] + cx0, b[1] + cy0, b[2] + cx0, b[3] + cy0]); ev_scores.append(float(s)); ev_reg.append(ri)
    evidence = []
    if ev_boxes:                                        # regions can overlap: suppress duplicates across them
        tb, ts = torch.tensor(ev_boxes, dtype=torch.float32), torch.tensor(ev_scores)
        keep = torchvision.ops.nms(tb, ts, 0.5).tolist()
        keep.sort(key=lambda i: (ev_reg[i], ev_boxes[i][1], ev_boxes[i][0]))
        evidence = [([int(v) for v in ev_boxes[i]], ev_scores[i], ev_reg[i]) for i in keep]
    return regions, evidence
