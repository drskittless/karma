"""Synthetic booklets for development. Deterministic; contains no real student data."""
from __future__ import annotations

import hashlib

from karma.domain import Manifest, PageRevision

SET_ID = "X-MATHS-STD-041-SQP-2025-26"


def checksum(*parts: object) -> str:
    return hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()


def manifest(booklet_id: str = "BK0001", pages: int = 8, supplements: tuple[str, ...] = ()) -> Manifest:
    return Manifest(booklet_id, SET_ID, pages, supplements)


def page(booklet_id: str, n: int, rev: int = 1, *, blank: bool = False, supplement: str | None = None,
         seed: str = "") -> PageRevision:
    return PageRevision(booklet_id, n, rev, checksum(booklet_id, supplement, n, rev, seed),
                        f"masters/{booklet_id}/{supplement or 'main'}/p{n:02d}r{rev}.png",
                        blank_suspected=blank, supplement_id=supplement)


def pages(m: Manifest, variant: str = "valid", at: int = 3) -> list[PageRevision]:
    """Variants: valid | missing | duplicate | duplicate_image | mislinked | blank."""
    ps = [page(m.booklet_id, n) for n in range(1, m.expected_pages + 1)]
    if variant == "valid":
        return ps
    if variant == "missing":
        return [p for p in ps if p.page_no != at]
    if variant == "duplicate":                         # same page number captured twice (repeated spread)
        return ps + [page(m.booklet_id, at, seed="again")]
    if variant == "duplicate_image":                   # identical image filed under the next page number
        src = ps[at - 1]
        return [p if p.page_no != at + 1 else PageRevision(p.booklet_id, p.page_no, 1, src.checksum, src.image_ref)
                for p in ps]
    if variant == "mislinked":                         # page from another booklet slipped in
        return [p if p.page_no != at else page("BK9999", at) for p in ps]
    if variant == "blank":
        return [p if p.page_no != at else page(m.booklet_id, at, blank=True) for p in ps]
    raise ValueError(variant)
