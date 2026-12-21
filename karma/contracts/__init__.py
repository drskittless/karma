"""Frozen interfaces shared by the marking engine and workflow application."""

from .fake import FakeMarkingService
from .marking import MarkRequest, MarkResult, MarkingService, SchemeStep, StepAward, validate_result
from .scheme_adapter import from_scheme

__all__ = ["FakeMarkingService", "MarkRequest", "MarkResult", "MarkingService", "SchemeStep", "StepAward",
           "from_scheme", "validate_result"]
