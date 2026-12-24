"""Loader for the trained karma_train detectors kept in the private karma-data repository (decision K27).

The folder is a karma-data clone, given by KARMA_TRAINED_DIR (or passed in); it is never hard-coded.
  <folder>/weights/MANIFEST.tsv            sha256<TAB>file, one line per weights file
  <folder>/weights/region_detector.pt      answer regions on a full page
  <folder>/weights/evidence_detector.pt    evidence inside one answer region

Before a file is loaded its SHA-256 must match the manifest, and it is opened with torch.load(weights_only=True).
Each `load` builds one detector and keeps no other, so a caller can free the first before loading the second.
Pages are prepared exactly as in training (research/karma_train): upright, 150 DPI, pink/red examiner ink painted
white; each answer region is cropped with 12 px of padding, clipped to the page; duplicate evidence boxes from
overlapping regions are removed (NMS 0.5). Trial models only: scores are the model's own, not accuracies.
"""
from __future__ import annotations

import hashlib
import os
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

KINDS = {"region": "region_detector.pt", "evidence": "evidence_detector.pt"}
TASKS = {"region": "regions", "evidence": "evidence"}       # meta["task"] written by train_detector.py
DETECTIONS = {"region": 40, "evidence": 20}                 # box_detections_per_img used in training
THRESHOLDS = {"region": 0.5, "evidence": 0.3}               # predict.py defaults
REGION_PAD = 12
NMS_IOU = 0.5
MIN_CROP = 16
RENDER_DPI = 150
ENV = "KARMA_TRAINED_DIR"

# examiner-ink mask, identical to research/karma_train/preprocess.py
HUE_LO, HUE_HI = 12, 155
SAT_MIN, VAL_MIN = 60, 60


class ModelUnavailable(RuntimeError):
    """A trained model is missing or failed its check. The text says why and can be shown to a person."""


@dataclass(frozen=True)
class Found:
    box: tuple[float, float, float, float]          # x0, y0, x1, y1 in page pixels
    score: float                                    # the model's own score, not an accuracy
    parent: int | None = None                       # evidence only: index of the answer region it lies in


def mask_examiner_ink(rgb: np.ndarray) -> np.ndarray:
    """Copy of an RGB page with saturated pink/red pixels (slightly dilated) painted white."""
    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    m = (((h < HUE_LO) | (h > HUE_HI)) & (s > SAT_MIN) & (v > VAL_MIN)).astype(np.uint8)
    m = cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=2).astype(bool)
    out = rgb.copy()
    out[m] = 255
    return out


def region_crop(xyxy, w: int, h: int, pad: int = REGION_PAD) -> tuple[int, int, int, int]:
    """Padded crop of an answer region, clipped to the page (same rule as training)."""
    x0, y0, x1, y1 = (int(round(float(v))) for v in xyxy)
    return max(0, x0 - pad), max(0, y0 - pad), min(w, x1 + pad), min(h, y1 + pad)


def read_manifest(path: Path) -> dict[str, str]:
    """file name -> lower-case SHA-256. Raises ModelUnavailable when the file is missing or malformed."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise ModelUnavailable(f"no checksum list ({path.parent.name}/{path.name}) in the models folder") from None
    if not lines or lines[0].split("\t") != ["sha256", "file"]:
        raise ModelUnavailable("the checksum list does not start with 'sha256<TAB>file'")
    out = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != 2 or len(parts[0]) != 64 or any(c not in "0123456789abcdef" for c in parts[0]):
            raise ModelUnavailable("the checksum list has a malformed line")
        out[parts[1]] = parts[0]
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 24), b""):
            h.update(block)
    return h.hexdigest()


class TrainedModels:
    """The tester's `Models`: problem(kind) is cheap (no hashing); load(kind) checks the checksum and builds it."""

    def __init__(self, folder: str | os.PathLike | None = None, threads: int | None = None) -> None:
        raw = folder if folder is not None else os.environ.get(ENV, "")
        self.folder = Path(raw).expanduser().resolve() if str(raw).strip() else None
        self.threads = threads or int(os.environ.get("KARMA_HWR_THREADS", str(min(6, os.cpu_count() or 4))))
        self._failed: dict[str, tuple[tuple, str]] = {}     # kind -> (file stamp, reason) of a failed check
        self._lock = threading.Lock()

    def _path(self, kind: str) -> Path:
        if kind not in KINDS:
            raise ModelUnavailable(f"unknown model kind {kind!r}")
        if self.folder is None:
            raise ModelUnavailable(f"no models folder is set ({ENV})")
        return self.folder / "weights" / KINDS[kind]

    @staticmethod
    def _stamp(path: Path) -> tuple:
        st = path.stat()
        return st.st_size, st.st_mtime_ns

    def problem(self, kind: str) -> str:
        try:
            path = self._path(kind)
            if not path.is_file():
                return f"{path.name} is not in the models folder"
            if path.name not in read_manifest(path.parent / "MANIFEST.tsv"):
                return f"{path.name} has no line in the checksum list"
            failed = self._failed.get(kind)
            if failed and failed[0] == self._stamp(path):
                return failed[1]
            return ""
        except ModelUnavailable as e:
            return str(e)
        except OSError as e:
            return f"the models folder cannot be read ({type(e).__name__})"

    def load(self, kind: str) -> Detector:
        reason = self.problem(kind)
        if reason:
            raise ModelUnavailable(reason)
        path = self._path(kind)
        with self._lock:
            stamp = self._stamp(path)
            want = read_manifest(path.parent / "MANIFEST.tsv")[path.name]
            if sha256(path) != want:
                self._failed[kind] = (stamp, f"{path.name} does not match its checksum")
                raise ModelUnavailable(self._failed[kind][1])
            try:
                model = _build(kind, path, self.threads)
            except ModelUnavailable as e:
                self._failed[kind] = (stamp, str(e))
                raise
            self._failed.pop(kind, None)
        return Detector(kind, model)


def _build(kind: str, path: Path, threads: int):
    try:
        import torch
        import torchvision
        from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
    except ImportError:
        raise ModelUnavailable("torch and torchvision are not installed (install the 'models' extra)") from None
    torch.set_num_threads(threads)
    try:
        ck = torch.load(path, map_location="cpu", weights_only=True)
    except Exception as e:                                   # a file that needs code to unpickle is refused here
        raise ModelUnavailable(f"{path.name} cannot be opened safely ({type(e).__name__})") from None
    meta = ck.get("meta") if isinstance(ck, dict) else None
    if not isinstance(meta, dict) or not isinstance(ck.get("model"), dict):
        raise ModelUnavailable(f"{path.name} is not a karma_train detector checkpoint")
    if meta.get("task") != TASKS[kind] or meta.get("arch") != "fasterrcnn_mobilenet_v3_large_fpn":
        raise ModelUnavailable(f"{path.name} holds a {meta.get('task')!r} model, not the {kind} model")
    if meta.get("render_dpi") != RENDER_DPI or meta.get("region_pad") != REGION_PAD or not meta.get("examiner_ink_masked"):
        raise ModelUnavailable(f"{path.name} was trained with page settings this loader does not apply")
    classes = meta.get("classes") or []
    m = torchvision.models.detection.fasterrcnn_mobilenet_v3_large_fpn(
        weights=None, weights_backbone=None, num_classes=91, min_size=int(meta["min_size"]),
        max_size=int(meta["max_size"]), box_detections_per_img=DETECTIONS[kind])
    m.roi_heads.box_predictor = FastRCNNPredictor(m.roi_heads.box_predictor.cls_score.in_features, len(classes))
    try:
        m.load_state_dict(ck["model"])
    except (RuntimeError, KeyError) as e:
        raise ModelUnavailable(f"{path.name} does not fit the detector it should hold ({type(e).__name__})") from None
    return m.eval()


class Detector:
    """One loaded detector. find() takes an upright 150-DPI page (HxWx3 uint8 RGB) and returns Found boxes."""

    def __init__(self, kind: str, model, threshold: float | None = None) -> None:
        self.kind, self.model = kind, model
        self.threshold = THRESHOLDS[kind] if threshold is None else float(threshold)

    def _run(self, rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        import torch
        x = torch.from_numpy(np.ascontiguousarray(rgb)).permute(2, 0, 1).float() / 255
        with torch.inference_mode():
            o = self.model([x])[0]
        keep = o["scores"] >= self.threshold
        return o["boxes"][keep].numpy(), o["scores"][keep].numpy()

    def find(self, rgb, regions: list[tuple] | None = None) -> list[Found]:
        rgb = np.asarray(rgb)
        if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
            raise ValueError("expected an HxWx3 uint8 RGB page")
        page = mask_examiner_ink(rgb)
        if self.kind == "region":
            boxes, scores = self._run(page)
            order = np.lexsort((boxes[:, 0], boxes[:, 1])) if len(boxes) else []
            return [Found(tuple(float(v) for v in boxes[i]), float(scores[i])) for i in order]
        return self._evidence(page, regions or [])

    def _evidence(self, page: np.ndarray, regions: list[tuple]) -> list[Found]:
        h, w = page.shape[:2]
        boxes, scores, parents = [], [], []
        for ri, xyxy in enumerate(regions):
            cx0, cy0, cx1, cy1 = region_crop(xyxy, w, h)
            if cx1 - cx0 < MIN_CROP or cy1 - cy0 < MIN_CROP:
                continue
            eb, es = self._run(page[cy0:cy1, cx0:cx1])
            for b, s in zip(eb, es):
                boxes.append([b[0] + cx0, b[1] + cy0, b[2] + cx0, b[3] + cy0])
                scores.append(float(s))
                parents.append(ri)
        if not boxes:
            return []
        keep = nms(np.asarray(boxes, np.float32), np.asarray(scores, np.float32), NMS_IOU)
        keep.sort(key=lambda i: (parents[i], boxes[i][1], boxes[i][0]))
        return [Found(tuple(float(v) for v in boxes[i]), scores[i], parents[i]) for i in keep]


def nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> list[int]:
    """Indices kept by torchvision's non-maximum suppression (same call as training's predict path)."""
    import torch
    import torchvision
    return torchvision.ops.nms(torch.from_numpy(boxes), torch.from_numpy(scores), iou).tolist()
