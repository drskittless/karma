"""The one place real readers are wired to karma/automark. Importing this module loads no model and no ML library."""
from __future__ import annotations

import io
import os
import threading

from karma.automark import LineReading, MathsMarker, ReaderUnavailable

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000                           # untrusted scans: refuse decompression bombs before decoding


def normalise_box(box, width: int, height: int) -> tuple[float, float, float, float] | None:
    """Pixel box -> (x0, y0, x1, y1) in [0, 1], clamped; None when it is unusable."""
    try:
        x0, y0, x1, y1 = (float(v) for v in box)
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    n = [min(1.0, max(0.0, v)) for v in (x0 / width, y0 / height, x1 / width, y1 / height)]
    return (n[0], n[1], max(n[0], n[2]), max(n[1], n[3]))


class TexTellerReader:
    """Reads a maths answer image as LaTeX lines with TexTeller 3 (local CPU). Builds the model on first use."""

    name = "texteller"

    def __init__(self) -> None:
        self._lock = threading.Lock()                   # guards the lazy build and serialises inference
        self._lines = None

    def _model(self):
        if self._lines is None:
            from karma_ml.hwr.recognizers import TexTellerLines
            self._lines = TexTellerLines(threads=int(os.environ.get("KARMA_HWR_THREADS", min(6, os.cpu_count() or 4))))
        return self._lines

    @staticmethod
    def _decode(image: bytes):
        if not isinstance(image, (bytes, bytearray)) or not image:
            raise ReaderUnavailable("no image bytes")
        if len(image) > MAX_IMAGE_BYTES:
            raise ReaderUnavailable("image file is too large")
        try:
            from PIL import Image
            with Image.open(io.BytesIO(image)) as im:
                w, h = im.size
            if w * h > MAX_IMAGE_PIXELS:
                raise ReaderUnavailable("image has too many pixels")
            import cv2
            import numpy as np
            bgr = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR)
        except ReaderUnavailable:
            raise
        except Exception as e:                          # PIL, cv2 and bomb errors on untrusted bytes
            raise ReaderUnavailable("image could not be decoded") from e
        if bgr is None:
            raise ReaderUnavailable("image could not be decoded")
        return bgr

    def read(self, image: bytes) -> list[LineReading]:
        bgr = self._decode(image)
        h, w = bgr.shape[:2]
        try:
            with self._lock:
                readings = self._model().read(bgr)
        except ReaderUnavailable:
            raise
        except Exception as e:                          # ModelFilesInvalid, ImportError, OSError, runtime failures
            raise ReaderUnavailable(f"TexTeller unavailable: {type(e).__name__}: {e}") from e
        return [LineReading(r.text, float(r.confidence), r.min_conf, normalise_box(r.box, w, h), True)
                for r in readings]


def maths_marker() -> MathsMarker:
    return MathsMarker(reader=TexTellerReader())
