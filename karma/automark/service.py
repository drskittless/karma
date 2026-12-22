"""Picks the marker for a question. Pure: readers are injected into the markers."""
from __future__ import annotations

from karma.contracts.marking import MarkingService, MarkRequest, MarkResult


class QuestionMarker:
    """A `MarkingService` that sends multiple-choice questions to `choice` and everything else to `maths`. Each marker
    refers what it cannot mark, so a question neither one supports goes to the teacher."""

    def __init__(self, maths: MarkingService, choice: MarkingService) -> None:
        self.maths, self.choice = maths, choice

    def mark(self, req: MarkRequest) -> MarkResult:
        return (self.choice if any(s.kind == "mcq" for s in req.steps) else self.maths).mark(req)
