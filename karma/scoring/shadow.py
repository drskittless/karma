"""Shadow store: machine proposals kept apart from official marks (gate 3).

Nothing here references a Workspace, so proposals cannot change marks. Proposals stay hidden from
teachers unless the examination's AI-suggestion setting is enabled with a written authorisation (report p.11).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


class Hidden(PermissionError):
    pass


@dataclass(frozen=True)
class Proposal:
    booklet_id: str
    question_id: str
    item_id: str                 # step or rubric point
    proposal: str                # e.g. evidenced / supported / refer
    proposed_ticks: int
    model_version: str
    detail: Any
    timestamp: str


class ShadowLog:
    def __init__(self) -> None:
        self._items: list[Proposal] = []
        self._display_authorisation: str | None = None

    def add(self, booklet_id: str, question_id: str, item_id: str, proposal: str, proposed_ticks: int,
            model_version: str, detail: Any = None) -> Proposal:
        p = Proposal(booklet_id, question_id, item_id, proposal, proposed_ticks, model_version, detail,
                     datetime.now(timezone.utc).isoformat())
        self._items.append(p)
        return p

    def restore(self, proposals) -> None:
        """Reload proposals kept in persistent storage (karma_web). Visibility rules are unchanged."""
        self._items.extend(p for p in proposals if isinstance(p, Proposal))

    def for_evaluation(self) -> tuple[Proposal, ...]:
        """Offline comparison with adjudicated marks only."""
        return tuple(self._items)

    def authorise_display(self, written_authorisation_ref: str) -> None:
        if not written_authorisation_ref:
            raise ValueError("showing AI suggestions needs a written authorisation reference")
        self._display_authorisation = written_authorisation_ref

    def for_examiner(self, booklet_id: str) -> tuple[Proposal, ...]:
        if self._display_authorisation is None:
            raise Hidden("AI suggestions are not enabled for this examination")
        return tuple(p for p in self._items if p.booklet_id == booklet_id)
