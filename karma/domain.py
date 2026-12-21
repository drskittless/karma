"""M02 Exams: core capture entities. Masters are immutable; changes create new revisions."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Manifest:
    """What an approved barcode says the booklet must contain."""
    booklet_id: str
    set_id: str
    expected_pages: int                 # main booklet page faces, numbered 1..expected_pages
    supplements: tuple[str, ...] = ()   # supplement IDs explicitly linked to this booklet


@dataclass(frozen=True)
class PageRevision:
    """One captured image of one page. A rescan is a new revision, never an overwrite."""
    booklet_id: str                 # booklet the page's own barcode/ID claims
    page_no: int
    revision: int
    checksum: str                   # SHA-256 of the original colour master
    image_ref: str                  # pointer to the immutable master in storage
    blank_suspected: bool = False
    supplement_id: str | None = None
    reason: str = ""                # why this revision exists (e.g. rescan reason)

    @property
    def key(self) -> tuple[str, int, int]:
        return (self.booklet_id, self.page_no, self.revision)


class QuestionState(str, Enum):
    MARKED = "marked"
    CONFIRMED_BLANK = "confirmed_blank"
    EXCLUDED_BY_CHOICE = "excluded_by_choice"
    PENDING = "pending"
    REFERRED = "referred"
