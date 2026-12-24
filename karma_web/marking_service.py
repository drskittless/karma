"""The real marking service for the web app. It uses the models reading.py has already loaded, so none loads twice."""
from __future__ import annotations

import io
from collections.abc import Callable

import numpy as np
from PIL import Image

from karma.automark import ChoiceMarker, LineReading, MathsMarker
from karma.automark.service import QuestionMarker
from karma.contracts.marking import MarkRequest, MarkResult
from karma_ml.factory import MAX_IMAGE_PIXELS, normalise_box
from karma_web import reading
from karma_web.config import Settings


class _SharedReader:
    """AnswerReader over a model held by reading.py. `lines` and `error` keep what the last read returned or raised."""

    def __init__(self, model_name: str, latex: bool) -> None:
        self.name, self.latex = model_name or "none", latex
        self.lines: list[LineReading] = []
        self.error: reading.ReadingUnavailable | None = None
        self.tidy: Callable[[list[LineReading]], list[LineReading]] | None = None

    def read(self, image: bytes) -> list[LineReading]:
        with Image.open(io.BytesIO(image)) as img:      # the endpoint limits the upload; its own PNG may be larger
            if img.width * img.height > MAX_IMAGE_PIXELS:
                raise ValueError("image has too many pixels")
            bgr = np.ascontiguousarray(np.asarray(img.convert("RGB"))[:, :, ::-1])
        height, width = bgr.shape[:2]
        try:
            if self.name == "none":
                raise reading.ReadingUnavailable("this reader is switched off")
            model = reading._model(self.name)
            with reading.inference(self.name):
                found = model.read(bgr)
        except reading.ReadingUnavailable as e:
            self.error = e
            raise
        self.lines = [LineReading(r.text, float(r.confidence), r.min_conf, normalise_box(r.box, width, height), self.latex)
                      for r in found]
        return self.tidy(self.lines) if self.tidy else self.lines


class QuestionService:
    """Marks one question. Make a new one per request: `lines_read` belongs to the last answer.
    Raises reading.ReadingUnavailable when the model it needs is missing, off or busy; nothing is ever made up."""

    def __init__(self, settings: Settings, tidy: Callable[[list[LineReading]], list[LineReading]] | None = None) -> None:
        """`tidy` may clean the maths lines before they are marked, such as removing a written question number."""
        self._readers = (_SharedReader(settings.maths_model, True), _SharedReader(settings.hwr_model, False))
        maths, text = self._readers
        maths.tidy = tidy
        self._marker = QuestionMarker(MathsMarker(maths, suggest=True), ChoiceMarker(text))

    def mark(self, req: MarkRequest) -> MarkResult:
        result = self._marker.mark(req)
        for reader in self._readers:                    # the markers turn a reader error into a referral
            if reader.error:
                raise reader.error
        return result

    @property
    def lines_read(self) -> list[LineReading]:
        return [line for reader in self._readers for line in reader.lines]


def read_maths(settings: Settings, rgb) -> list[LineReading]:
    """One small RGB image read by the maths reader. Raises reading.ReadingUnavailable."""
    out = io.BytesIO()
    Image.fromarray(rgb).save(out, "PNG", compress_level=1)
    return _SharedReader(settings.maths_model, True).read(out.getvalue())
