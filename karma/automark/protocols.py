"""Reader interface: turns an answer image into confidence-scored text lines. No model code lives here."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence


@dataclass(frozen=True)
class LineReading:
    text: str
    confidence: float                                   # mean token confidence, 0..1
    min_conf: float | None                              # lowest token confidence, None when unknown
    box: tuple[float, float, float, float] | None       # normalized x0, y0, x1, y1
    latex: bool                                         # text is LaTeX and needs conversion to linear form


class ReaderUnavailable(RuntimeError):
    """The reader cannot run (weights missing, backend down). The caller routes the answer to a teacher."""


class AnswerReader(Protocol):
    name: str

    def read(self, image: bytes) -> Sequence[LineReading]: ...
