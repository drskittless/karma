"""Frozen interfaces shared by the marking engine and workflow application."""

from .marking import MarkRequest, MarkResult, MarkingService, SchemeStep, StepAward

__all__ = ["MarkRequest", "MarkResult", "MarkingService", "SchemeStep", "StepAward"]
