"""Automatic marking engines. Pure: no web, ML or research imports."""

from .choice import CHOICE_THRESHOLD, ChoiceMarker
from .confidence import DEFAULT_THRESHOLD, MIN_TOKEN_WEIGHT, line_confidence, question_confidence
from .maths import MODEL, MODEL_VERSION, MathsMarker
from .protocols import AnswerReader, LineReading, ReaderUnavailable

__all__ = ["AnswerReader", "CHOICE_THRESHOLD", "ChoiceMarker", "DEFAULT_THRESHOLD", "LineReading",
           "MIN_TOKEN_WEIGHT", "MODEL", "MODEL_VERSION", "MathsMarker", "ReaderUnavailable", "line_confidence", "question_confidence"]
