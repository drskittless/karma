"""M05 Reconciliation: block release until the complete manifest passes.

Checks run independently: page numbers vs expected count, duplicates by number and by checksum,
pages claiming another booklet, unconfirmed apparently-blank pages. Rescans add revisions and never
overwrite; listeners are told so dependent marks can be invalidated.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from karma.audit import AuditLog
from karma.domain import Manifest, PageRevision


class Kind(str, Enum):
    INVALID_MANIFEST = "invalid_manifest"
    MISSING = "missing_page"
    DUPLICATE_PAGE = "duplicate_page_number"
    DUPLICATE_IMAGE = "duplicate_image"
    MISLINKED = "mislinked_page"
    UNEXPECTED = "unexpected_page_number"
    UNKNOWN_SUPPLEMENT = "unknown_supplement"
    BLANK_UNCONFIRMED = "blank_needs_confirmation"


@dataclass(frozen=True)
class Discrepancy:
    kind: Kind
    page_no: int | None
    detail: str


def reconcile(manifest: Manifest, pages: list[PageRevision], confirmed_blanks: set[int] = frozenset()) -> list[Discrepancy]:
    """Pure check over the *current* revisions of a booklet. Empty list means release may proceed."""
    out: list[Discrepancy] = []
    if manifest.expected_pages <= 0:
        out.append(Discrepancy(Kind.INVALID_MANIFEST, None, "manifest must expect at least one page"))
    own = []
    for p in pages:
        if p.booklet_id != manifest.booklet_id:
            out.append(Discrepancy(Kind.MISLINKED, p.page_no, f"page claims booklet {p.booklet_id}"))
        elif p.supplement_id is not None and p.supplement_id not in manifest.supplements:
            out.append(Discrepancy(Kind.UNKNOWN_SUPPLEMENT, p.page_no, f"supplement {p.supplement_id} not linked"))
        else:
            own.append(p)

    main = [p for p in own if p.supplement_id is None]
    counts = Counter(p.page_no for p in main)
    for n, c in sorted(counts.items()):
        if c > 1:
            out.append(Discrepancy(Kind.DUPLICATE_PAGE, n, f"{c} current images for page {n}"))
        if not 1 <= n <= manifest.expected_pages:
            out.append(Discrepancy(Kind.UNEXPECTED, n, f"manifest expects pages 1..{manifest.expected_pages}"))
    for n in range(1, manifest.expected_pages + 1):
        if n not in counts:
            out.append(Discrepancy(Kind.MISSING, n, f"page {n} not captured"))

    by_sum: dict[str, list[PageRevision]] = {}
    for p in own:
        by_sum.setdefault(p.checksum, []).append(p)
    for group in by_sum.values():
        if len(group) > 1:
            nums = sorted(p.page_no for p in group)
            out.append(Discrepancy(Kind.DUPLICATE_IMAGE, nums[1], f"identical image on pages {nums}"))

    for p in own:
        if p.blank_suspected and p.page_no not in confirmed_blanks:
            out.append(Discrepancy(Kind.BLANK_UNCONFIRMED, p.page_no, "apparently blank: operator must confirm"))
    return out


class ReleaseBlocked(Exception):
    def __init__(self, discrepancies: list[Discrepancy]) -> None:
        super().__init__("; ".join(f"{d.kind.value}@{d.page_no}: {d.detail}" for d in discrepancies))
        self.discrepancies = discrepancies


SupersedeListener = Callable[[PageRevision, PageRevision], None]


class BookletCapture:
    """Stateful capture session for one locked booklet. All history is retained."""

    def __init__(self, manifest: Manifest, audit: AuditLog, station: str) -> None:
        self.manifest, self._audit, self._station = manifest, audit, station
        self.history: list[PageRevision] = []       # every revision ever captured, never deleted
        self._superseded: set[tuple[str, int, int]] = set()
        self.confirmed_blanks: set[int] = set()
        self.released = False
        self._listeners: list[SupersedeListener] = []

    def on_supersede(self, fn: SupersedeListener) -> None:
        self._listeners.append(fn)

    def current(self) -> list[PageRevision]:
        return [p for p in self.history if p.key not in self._superseded]

    def add(self, page: PageRevision) -> None:
        self.history.append(page)
        self.released = False
        self._audit.append(self._station, "page_captured", booklet_id=page.booklet_id,
                           page_no=page.page_no, revision=page.revision, checksum=page.checksum)

    def remove_stray(self, page: PageRevision, reason: str) -> None:
        """Take a duplicate or mislinked image out of the current set. It stays in history."""
        self._superseded.add(page.key)
        self._audit.append(self._station, "page_withdrawn", booklet_id=page.booklet_id,
                           page_no=page.page_no, revision=page.revision, reason=reason)

    def confirm_blank(self, page_no: int, operator: str) -> None:
        self.confirmed_blanks.add(page_no)
        self._audit.append(operator, "blank_confirmed", booklet_id=self.manifest.booklet_id, page_no=page_no)

    def supersede(self, page_no: int, checksum: str, image_ref: str, reason: str, **flags) -> PageRevision:
        if not reason:
            raise ValueError("a rescan needs a recorded reason")
        olds = [p for p in self.current() if p.page_no == page_no and p.supplement_id is None]
        rev = 1 + max((p.revision for p in self.history if p.page_no == page_no), default=0)
        new = PageRevision(self.manifest.booklet_id, page_no, rev, checksum, image_ref, reason=reason, **flags)
        for old in olds:
            self._superseded.add(old.key)
        self.history.append(new)
        self._audit.append(self._station, "page_rescanned", booklet_id=new.booklet_id, page_no=page_no,
                           revision=rev, prior_revisions=[o.revision for o in olds], reason=reason, checksum=checksum)
        for old in olds:
            for fn in self._listeners:
                fn(old, new)
        if self.released:
            self.released = False   # a changed page must pass reconciliation again
        return new

    def check(self) -> list[Discrepancy]:
        return reconcile(self.manifest, self.current(), self.confirmed_blanks)

    def release(self, operator: str) -> None:
        problems = self.check()
        if problems:
            self._audit.append(operator, "release_blocked", booklet_id=self.manifest.booklet_id,
                               reasons=[f"{d.kind.value}@{d.page_no}" for d in problems])
            raise ReleaseBlocked(problems)
        self.released = True
        self._audit.append(operator, "booklet_released", booklet_id=self.manifest.booklet_id,
                           pages=[(p.page_no, p.revision) for p in self.current()])
