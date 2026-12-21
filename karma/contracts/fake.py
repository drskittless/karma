"""Deterministic fake for workflow and contract tests; no model or data dependency."""
from __future__ import annotations

from fractions import Fraction
from typing import Mapping

from .marking import MarkRequest, MarkResult, MarkingService, StepAward


class FakeMarkingService:
    def __init__(self, scripted: Mapping[str, MarkResult] | None = None) -> None:
        self.scripted = dict(scripted or {})

    def mark(self, req: MarkRequest) -> MarkResult:
        if req.question_id in self.scripted:
            return self.scripted[req.question_id]
        return MarkResult(
            question_id=req.question_id,
            route="teacher",
            marks=None,
            max_marks=req.max_marks,
            confidence=0.0,
            steps=tuple(StepAward(s.id, Fraction(0), "", 0.0) for s in req.steps),
            reason="fake service has no scripted result",
            model="fake",
            model_version="fake-1",
            threshold=1.0,
            timings_ms={"total": 0},
        )
