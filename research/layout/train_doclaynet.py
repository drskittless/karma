"""M07 layout pretraining on the DocLayNet v1.1 subset (CPU). SSDLite + MobileNetV3-Large (ImageNet backbone).

This is pretraining on printed pages only. Accuracy on handwritten answer booklets must be measured separately
on booklet data later. Every number printed here is measured, nothing is estimated.

Usage (from the project root):
  python -m research.layout.train_doclaynet --smoke                 # speed + pipeline check
  python -m research.layout.train_doclaynet --size 320 --epochs 3   # real run (choose after the smoke run)
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import shutil
import time
from functools import partial
from pathlib import Path

from karma import paths  # noqa: E402

DATA = paths.data_dir()
os.environ.setdefault("TORCH_HOME", str(DATA / "torch"))     # torchvision finds the verified backbone here

import pyarrow.parquet as pq                                  # noqa: E402
import torch                                                  # noqa: E402
from PIL import Image                                         # noqa: E402
from torch import nn                                          # noqa: E402
from torch.utils.data import DataLoader, IterableDataset, get_worker_info  # noqa: E402
from torchvision.models import MobileNet_V3_Large_Weights, mobilenet_v3_large  # noqa: E402
from torchvision.models.detection import _utils as det_utils  # noqa: E402
from torchvision.models.detection.anchor_utils import DefaultBoxGenerator  # noqa: E402
from torchvision.models.detection.ssd import SSD              # noqa: E402
from torchvision.models.detection.ssdlite import SSDLiteHead, _mobilenet_extractor  # noqa: E402
from torchvision.transforms.functional import pil_to_tensor   # noqa: E402

CLASSES = ["background", "Caption", "Footnote", "Formula", "List-item", "Page-footer", "Page-header",
           "Picture", "Section-header", "Table", "Text", "Title"]          # DocLayNet README ids 1..11
PARQUET = DATA / "datasets" / "doclaynet" / "data"
BACKBONE = "mobilenet_v3_large-8738ca79.pth"


def ensure_backbone() -> None:
    dst = Path(os.environ["TORCH_HOME"]) / "hub" / "checkpoints" / BACKBONE
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(DATA / "models" / "mobilenet_v3" / BACKBONE, dst)


def build_model(size: int, num_classes: int = len(CLASSES)) -> SSD:
    """torchvision's ssdlite320_mobilenet_v3_large builder with the input size made a parameter."""
    ensure_backbone()
    norm = partial(nn.BatchNorm2d, eps=0.001, momentum=0.03)
    backbone = mobilenet_v3_large(weights=MobileNet_V3_Large_Weights.IMAGENET1K_V1, norm_layer=norm, reduced_tail=False)
    backbone = _mobilenet_extractor(backbone, 6, norm)
    anchors = DefaultBoxGenerator([[2, 3] for _ in range(6)], min_ratio=0.2, max_ratio=0.95)
    out_channels = det_utils.retrieve_out_channels(backbone, (size, size))
    return SSD(backbone, anchors, (size, size), num_classes,
               head=SSDLiteHead(out_channels, anchors.num_anchors_per_location(), num_classes, norm),
               score_thresh=0.001, nms_thresh=0.55, detections_per_img=300, topk_candidates=300,
               image_mean=[0.5, 0.5, 0.5], image_std=[0.5, 0.5, 0.5])


class DocLayNet(IterableDataset):
    """Streams parquet row groups; each worker takes a disjoint share of the groups."""

    def __init__(self, split: str, size: int, limit: int | None, shuffle: bool, seed: int = 0,
                 shards: set[int] | None = None) -> None:
        files = sorted(PARQUET.glob(f"{split}-*.parquet"))
        if shards is not None:          # shard index from "train-00009-of-00029-....parquet"
            files = [f for f in files if int(f.name.split("-")[1]) in shards]
            missing = shards - {int(f.name.split("-")[1]) for f in files}
            if missing:
                raise FileNotFoundError(f"{split} shards not downloaded: {sorted(missing)}")
        self.groups = [(f, g) for f in files for g in range(pq.ParquetFile(f).num_row_groups)]
        self.size, self.limit, self.shuffle, self.seed, self.epoch = size, limit, shuffle, seed, 0
        # Unshuffled + limited (validation): take every k-th row of every row group instead of the first
        # `limit` rows. The parquet rows are sorted by doc_category, so a prefix was 99.6% financial
        # reports (measured 2026-12-19) and mAP ignored the other five document types.
        total = sum(pq.ParquetFile(f).metadata.row_group(g).num_rows for f, g in self.groups)
        self.stride = max(1, total // limit) if (limit and not shuffle) else 1

    def __iter__(self):
        groups = list(self.groups)
        rng = random.Random(self.seed + self.epoch)
        if self.shuffle:
            rng.shuffle(groups)
        w = get_worker_info()
        wid, nw = (w.id, w.num_workers) if w else (0, 1)
        quota = None if self.limit is None or self.stride > 1 else math.ceil(self.limit / nw)
        n = 0
        for i, (f, g) in enumerate(groups):
            if i % nw != wid:
                continue
            k = 0
            # stream 32 rows at a time: a whole row group is ~0.5 GB of image bytes per worker
            for chunk in pq.ParquetFile(f).iter_batches(batch_size=32, row_groups=[g],
                                                         columns=["image", "bboxes", "category_id", "metadata"]):
                rows = chunk.to_pylist()
                if self.stride > 1:     # row index within the group: same sample for any worker count
                    rows = [r for j, r in enumerate(rows, start=k) if j % self.stride == 0]
                k += chunk.num_rows
                if self.shuffle:
                    rng.shuffle(rows)
                for r in rows:
                    if quota is not None and n >= quota:
                        return
                    item = self._convert(r)
                    if item is not None:
                        n += 1
                        yield item

    def _convert(self, r):
        img = Image.open(io.BytesIO(r["image"]["bytes"])).convert("RGB")
        W, H = r["metadata"]["coco_width"], r["metadata"]["coco_height"]
        sx, sy = self.size / W, self.size / H
        img = img.resize((self.size, self.size), Image.BILINEAR)
        boxes, labels = [], []
        for (x, y, w, h), c in zip(r["bboxes"], r["category_id"]):
            x0, y0, x1, y1 = x * sx, y * sy, (x + w) * sx, (y + h) * sy
            if x1 - x0 >= 1 and y1 - y0 >= 1:
                boxes.append([x0, y0, x1, y1]); labels.append(int(c))
        target = {"boxes": torch.tensor(boxes, dtype=torch.float32).reshape(-1, 4),
                  "labels": torch.tensor(labels, dtype=torch.int64),
                  "image_id": int(r["metadata"]["image_id"])}
        return pil_to_tensor(img).float().div_(255), target


def collate(batch):
    return tuple(zip(*batch))


def train_epoch(model, loader, opt, sched, log_every=20) -> tuple[int, float]:
    model.train()
    seen, t0 = 0, time.perf_counter()
    for step, (imgs, tgts) in enumerate(loader):
        if len(imgs) < 2:                      # backstop: BatchNorm needs more than one sample
            continue
        losses = model(list(imgs), list(tgts))
        loss = sum(losses.values())
        opt.zero_grad(); loss.backward(); opt.step(); sched.step()
        seen += len(imgs)
        if step % log_every == 0:
            el = time.perf_counter() - t0
            print(f"  step {step:5d}  imgs {seen:6d}  loss {loss.item():.3f}  "
                  f"({', '.join(f'{k}={v.item():.3f}' for k, v in losses.items())})  {seen / el:.2f} img/s", flush=True)
    return seen, time.perf_counter() - t0


@torch.no_grad()
def evaluate(model, loader) -> dict:
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval

    model.eval()
    gt = {"images": [], "annotations": [], "categories": [{"id": i, "name": n} for i, n in enumerate(CLASSES) if i]}
    dets, ann_id, t_inf, n = [], 1, 0.0, 0
    for imgs, tgts in loader:
        t0 = time.perf_counter()
        outs = model(list(imgs))
        t_inf += time.perf_counter() - t0
        for img, t, o in zip(imgs, tgts, outs):
            n += 1
            iid = t["image_id"]
            gt["images"].append({"id": iid, "width": img.shape[2], "height": img.shape[1]})
            for b, c in zip(t["boxes"].tolist(), t["labels"].tolist()):
                gt["annotations"].append({"id": ann_id, "image_id": iid, "category_id": c, "iscrowd": 0,
                                          "bbox": [b[0], b[1], b[2] - b[0], b[3] - b[1]],
                                          "area": (b[2] - b[0]) * (b[3] - b[1])}); ann_id += 1
            for b, s, c in zip(o["boxes"].tolist(), o["scores"].tolist(), o["labels"].tolist()):
                dets.append({"image_id": iid, "category_id": c, "score": s, "bbox": [b[0], b[1], b[2] - b[0], b[3] - b[1]]})
    result = {"images": n, "inference_s_per_img": t_inf / max(n, 1)}
    if not dets:
        return {**result, "mAP": 0.0, "mAP50": 0.0, "per_class_AP": {}}
    coco = COCO(); coco.dataset = gt; coco.createIndex()
    E = COCOeval(coco, coco.loadRes(dets), "bbox"); E.evaluate(); E.accumulate(); E.summarize()
    prec = E.eval["precision"]          # [iou, recall, class, area, maxdet]
    per = {}
    for k, cid in enumerate(E.params.catIds):
        p = prec[:, :, k, 0, -1]
        per[CLASSES[cid]] = float(p[p > -1].mean()) if (p > -1).any() else None
    return {**result, "mAP": float(E.stats[0]), "mAP50": float(E.stats[1]), "per_class_AP": per}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=320)
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--train-limit", type=int, default=None)
    ap.add_argument("--val-limit", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--out", default=str(DATA / "runs" / "layout"))
    ap.add_argument("--smoke", action="store_true", help="480 train + 200 val images, 1 epoch")
    ap.add_argument("--init", default=None, help="start from a checkpoint's weights (any input size)")
    ap.add_argument("--tag", default="", help="suffix for the run folder, e.g. _ft")
    ap.add_argument("--train-shards", default=None, help='train shard indices, e.g. "0 1 9 10" (default: all downloaded)')
    a = ap.parse_args()
    if a.smoke:
        a.train_limit, a.val_limit, a.epochs = 480, 200, 1
    torch.manual_seed(0)
    torch.set_num_threads(a.threads)

    out = Path(a.out) / f"ssdlite{a.size}{a.tag}"
    out.mkdir(parents=True, exist_ok=True)
    model = build_model(a.size)
    if a.init:
        ck = torch.load(a.init, map_location="cpu")
        model.load_state_dict(ck["model"])          # strict: conv/head shapes do not depend on input size
        print(f"initialised from {a.init} (trained at {ck['size']} px, epoch {ck['epoch']})")
    shards = {int(x) for x in a.train_shards.replace(",", " ").split()} if a.train_shards else None
    tr = DocLayNet("train", a.size, a.train_limit, shuffle=True, shards=shards)
    va = DocLayNet("val", a.size, a.val_limit, shuffle=False)
    # Only training workers persist. Persistent validation workers kept 4 processes alive at once and
    # exhausted the Windows commit limit at 512 px (crash at the start of epoch 2, 2026-12-19).
    # Training drops incomplete final batches: each worker batches its own share, so an epoch can end
    # with a 1-image batch, which BatchNorm cannot train on (crash at end of epoch, 2026-12-19).
    mk = lambda ds, keep: DataLoader(ds, batch_size=a.batch, collate_fn=collate, num_workers=a.workers,
                                     persistent_workers=keep and a.workers > 0, drop_last=keep)
    rows = sum(pq.ParquetFile(f).metadata.num_rows for f in {f for f, _ in tr.groups})
    n_train = min(a.train_limit, rows) if a.train_limit else rows
    steps = a.epochs * math.ceil(n_train / a.batch)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=a.lr, weight_decay=1e-4)
    warm = min(200, steps // 10 + 1)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, steps - warm))))
    print(f"train shards {sorted(shards) if shards else 'all'}")
    print(f"size {a.size}  train imgs/epoch {n_train}  epochs {a.epochs}  batch {a.batch}  steps {steps}  threads {a.threads}  workers {a.workers}")

    log, tl, vl = [], mk(tr, True), mk(va, False)
    for ep in range(a.epochs):
        tr.epoch = ep
        seen, secs = train_epoch(model, tl, opt, sched)
        ev = evaluate(model, vl) if a.val_limit else {}
        rec = {"epoch": ep + 1, "train_imgs": seen, "train_s": round(secs, 1), "train_img_per_s": round(seen / secs, 2), **ev}
        log.append(rec)
        print(json.dumps({k: v for k, v in rec.items() if k != "per_class_AP"}), flush=True)
        torch.save({"model": model.state_dict(), "size": a.size, "epoch": ep + 1, "classes": CLASSES}, out / f"epoch{ep + 1}.pt")
        (out / "log.json").write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main()
