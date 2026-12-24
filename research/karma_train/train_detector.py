"""Two-stage detector. Faster R-CNN MobileNetV3-FPN (COCO-pretrained) fine-tuned on CPU.

--task regions  : stage A, answer_region (green) boxes on full pages. Green boxes cover the whole booklet.
--task evidence : stage B, evidence (orange) boxes inside answer-region crops. Only regions that hold at least one
                  evidence box (by its `parent` id) are used: evidence was annotated only for assessed questions, so
                  most regions are unlabelled, not empty, and must not be trained as background.
Split by whole booklet (config.VAL_STUDENTS); config.EXCLUDE never used. Pages are already examiner-ink masked.
Writes weights/trained/{region,evidence}_detector/{best.pt,last.pt,metrics.json}; log in runs/.
    python -m research.karma_train.train_detector --task regions --epochs 12 --batch 1
    python -m research.karma_train.train_detector --task evidence --epochs 25 --batch 1 [--resume]
Memory: one training at a time; --batch 1 keeps peak use near 2 GB.
"""
import argparse
import json
import math
import random
import time

import numpy as np
import torch
import torchvision
from PIL import Image, ImageEnhance
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
from torchvision.transforms.functional import to_tensor

from . import config as C


# name -> (config attribute of the output dir, class names, min_size, max_size, max detections)
TASKS = {
    "regions": ("REGION_DETECTOR", ["__background__", "answer_region"], 640, 960, 40),
    "evidence": ("EVIDENCE_DETECTOR", ["__background__", "evidence"], 384, 1280, 20),
}


def task_dir(task):
    return getattr(C, TASKS[task][0])


def build_model(task, coco=True):
    _, classes, mn, mx, nd = TASKS[task]
    m = torchvision.models.detection.fasterrcnn_mobilenet_v3_large_fpn(
        weights=None, weights_backbone=None, num_classes=91, min_size=mn, max_size=mx, box_detections_per_img=nd)
    num_classes = len(classes)
    if coco:
        m.load_state_dict(torch.load(C.DET_COCO, map_location="cpu", weights_only=True))
    inf = m.roi_heads.box_predictor.cls_score.in_features
    m.roi_heads.box_predictor = FastRCNNPredictor(inf, num_classes)
    return m


def task_items(annotations, task, split, pad=C.REGION_PAD):
    """-> [(student, page file, crop xyxy or None, [(xyxy relative to the crop, label 1)])]. Pure: no files read."""
    items = []
    for b in annotations["booklets"]:
        if b["split"] != split or b["student"] in C.EXCLUDE:
            continue
        for p in b["pages"]:
            if task == "regions":
                items.append((b["student"], p["file"], None,
                              [(r["xyxy"], 1) for r in p["boxes"] if r["label"] == "answer_region"]))
                continue
            for g in (r for r in p["boxes"] if r["label"] == "answer_region"):
                ev = [r for r in p["boxes"] if r["label"] == "evidence" and r.get("parent") == g["id"]]
                if not ev:
                    continue                                   # unlabelled region: never trained as background
                cx0, cy0 = max(0, g["xyxy"][0] - pad), max(0, g["xyxy"][1] - pad)
                cx1, cy1 = min(p["w"], g["xyxy"][2] + pad), min(p["h"], g["xyxy"][3] + pad)
                rel = [([max(0, e["xyxy"][0] - cx0), max(0, e["xyxy"][1] - cy0),
                         min(cx1 - cx0, e["xyxy"][2] - cx0), min(cy1 - cy0, e["xyxy"][3] - cy0)], 1) for e in ev]
                rel = [r for r in rel if r[0][2] - r[0][0] > 2 and r[0][3] - r[0][1] > 2]
                if rel:
                    items.append((b["student"], p["file"], (cx0, cy0, cx1, cy1), rel))
    return items


def load_items(task, split):
    A = json.loads(C.ANNOTATIONS.read_text(encoding="utf-8"))
    return [(s, C.DATA / f, crop, anns) for s, f, crop, anns in task_items(A, task, split)]


def open_item(path, crop):
    img = Image.open(path).convert("RGB")
    return img.crop(crop) if crop else img


def rot90(img, boxes, k):
    """Rotate PIL image and xyxy boxes by k*90 degrees counter-clockwise."""
    for _ in range(k):
        w, h = img.size
        img = img.transpose(Image.ROTATE_90)
        boxes = [[y0, w - x1, y1, w - x0] for x0, y0, x1, y1 in boxes]
    return img, boxes


class PageSet(torch.utils.data.Dataset):
    def __init__(self, items, train):
        self.items, self.train = items, train

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        _, path, crop, anns = self.items[i]
        img = open_item(path, crop)
        boxes = [list(map(float, a[0])) for a in anns]
        labels = [a[1] for a in anns]
        if self.train:
            if random.random() < 0.3:                                  # some booklets are scanned sideways
                img, boxes = rot90(img, boxes, random.choice([1, 2, 3]))
            img = ImageEnhance.Contrast(img).enhance(random.uniform(0.7, 1.3))
            img = ImageEnhance.Brightness(img).enhance(random.uniform(0.8, 1.2))
        t = {"boxes": torch.tensor(boxes, dtype=torch.float32).reshape(-1, 4),
             "labels": torch.tensor(labels, dtype=torch.int64)}
        return to_tensor(img), t


def iou(a, b):
    x0, y0 = np.maximum(a[:, None, :2], b[None, :, :2]).transpose(2, 0, 1)
    x1, y1 = np.minimum(a[:, None, 2:], b[None, :, 2:]).transpose(2, 0, 1)
    inter = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    area = lambda z: (z[:, 2] - z[:, 0]) * (z[:, 3] - z[:, 1])
    return inter / (area(a)[:, None] + area(b)[None] - inter + 1e-9)


def average_precision(preds, gts, cls, thr=0.5):
    """VOC-style AP over a list of pages. preds: [(boxes, scores, labels)], gts: [(boxes, labels)]."""
    recs, npos = [], 0
    for (pb, ps, pl), (gb, gl) in zip(preds, gts):
        g = gb[gl == cls]; npos += len(g)
        p, s = pb[pl == cls], ps[pl == cls]
        order = np.argsort(-s); p, s = p[order], s[order]
        used = np.zeros(len(g), bool)
        ious = iou(p, g) if len(p) and len(g) else np.zeros((len(p), len(g)))
        for k in range(len(p)):
            j = int(ious[k].argmax()) if len(g) else -1
            tp = j >= 0 and ious[k, j] >= thr and not used[j]
            if tp:
                used[j] = True
            recs.append((s[k], tp))
    if npos == 0:
        return float("nan")
    recs.sort(key=lambda r: -r[0])
    tp = np.cumsum([r[1] for r in recs]); fp = np.cumsum([not r[1] for r in recs])
    rec, prec = tp / npos, tp / np.maximum(tp + fp, 1e-9)
    ap = 0.0
    for t in np.linspace(0, 1, 11):
        ap += (prec[rec >= t].max() if (rec >= t).any() else 0) / 11
    return float(ap)


@torch.no_grad()
def evaluate(model, items, classes):
    model.eval()
    preds, gts = [], []
    for _, path, crop, anns in items:
        img = to_tensor(open_item(path, crop))
        o = model([img])[0]
        preds.append((o["boxes"].numpy(), o["scores"].numpy(), o["labels"].numpy()))
        gts.append((np.array([a[0] for a in anns], float).reshape(-1, 4), np.array([a[1] for a in anns], int)))
    res = {name: average_precision(preds, gts, k) for k, name in enumerate(classes) if k}
    vals = [v for v in res.values() if not math.isnan(v)]
    res["mAP50"] = float(np.mean(vals)) if vals else 0.0
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True, choices=sorted(TASKS))
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--lr", type=float, default=0.01)
    ap.add_argument("--batch", type=int, default=1)
    ap.add_argument("--threads", type=int, default=14)
    ap.add_argument("--max-iters", type=int, default=0, help="smoke test: stop after N iterations")
    ap.add_argument("--resume", action="store_true")
    a = ap.parse_args()
    torch.set_num_threads(a.threads); random.seed(0); torch.manual_seed(0)
    _, classes, mn, mx, _ = TASKS[a.task]
    out = C.ensure_dir(task_dir(a.task))
    log = open(C.out_file(C.RUNS / f"{out.name}.log"), "a", encoding="utf-8")
    say = lambda s: (print(s, flush=True), log.write(s + "\n"), log.flush())

    train_items, val_items = load_items(a.task, "train"), load_items(a.task, "val")
    say(f"[{a.task}] train images {len(train_items)} | val images {len(val_items)} (val booklets "
        f"{sorted(C.VAL_STUDENTS)}, excluded {sorted(C.EXCLUDE)})")
    dl = torch.utils.data.DataLoader(PageSet(train_items, True), batch_size=a.batch, shuffle=True,
                                     num_workers=0, collate_fn=lambda b: tuple(zip(*b)))
    model = build_model(a.task)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.SGD(params, lr=a.lr, momentum=0.9, weight_decay=1e-4)
    total = a.epochs * len(dl); warm = min(100, total // 10)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda it: (it + 1) / warm if it < warm else 0.5 * (1 + math.cos(math.pi * (it - warm) / max(1, total - warm))))
    start, best, history = 0, -1.0, []
    if a.resume and (out / "last.pt").exists():
        ck = torch.load(out / "last.pt", map_location="cpu", weights_only=False)
        model.load_state_dict(ck["model"]); opt.load_state_dict(ck["opt"]); sched.load_state_dict(ck["sched"])
        start, best, history = ck["epoch"] + 1, ck["best"], ck["history"]
        say(f"resumed at epoch {start}")

    it = 0
    for ep in range(start, a.epochs):
        model.train(); t0 = time.time(); losses = []
        for imgs, tgts in dl:
            loss_d = model(list(imgs), list(tgts))
            loss = sum(loss_d.values())
            opt.zero_grad(); loss.backward(); torch.nn.utils.clip_grad_norm_(params, 10.0); opt.step(); sched.step()
            losses.append(loss.item()); it += 1
            if it % 20 == 0:
                say(f"ep {ep} it {it} loss {np.mean(losses[-20:]):.4f} lr {opt.param_groups[0]['lr']:.5f} "
                    f"{(time.time() - t0) / len(losses):.2f}s/it")
            if a.max_iters and it >= a.max_iters:
                say(f"smoke test done: {(time.time() - t0) / len(losses):.2f}s/it"); return
        m = evaluate(model, val_items, classes)
        rec = {"epoch": ep, "train_loss": float(np.mean(losses)), **m, "minutes": (time.time() - t0) / 60}
        history.append(rec); say(json.dumps(rec))
        meta = {"task": a.task, "classes": classes, "arch": "fasterrcnn_mobilenet_v3_large_fpn", "min_size": mn,
                "max_size": mx, "render_dpi": C.RENDER_DPI, "val_students": sorted(C.VAL_STUDENTS),
                "excluded": sorted(C.EXCLUDE), "examiner_ink_masked": True, "region_pad": C.REGION_PAD}
        if m["mAP50"] > best:
            best = m["mAP50"]
            torch.save({"model": model.state_dict(), "meta": meta, "val": m, "epoch": ep}, out / "best.pt")
            say(f"  new best mAP50 {best:.3f} -> {out / 'best.pt'}")
        torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(),
                    "epoch": ep, "best": best, "history": history, "meta": meta}, out / "last.pt")
        (out / "metrics.json").write_text(json.dumps({"best_mAP50": best, "history": history}, indent=1))


if __name__ == "__main__":
    main()
