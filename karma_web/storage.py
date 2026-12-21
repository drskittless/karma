"""Private content-addressed file store: originals are kept byte-for-byte and named by SHA-256."""
from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy.orm import Session

from karma_web.db import StoredFile


def put(session: Session, root: Path, data: bytes, mime: str, original_name: str = "") -> str:
    sha = hashlib.sha256(data).hexdigest()
    if session.get(StoredFile, sha) is None:
        path = root / sha[:2] / sha
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)                                  # atomic: no half-written masters
        session.add(StoredFile(sha256=sha, path=str(path), mime=mime, size=len(data),
                               original_name=original_name[:256]))
    return sha


def read(session: Session, sha: str) -> tuple[bytes, str]:
    row = session.get(StoredFile, sha)
    if row is None:
        raise KeyError(sha)
    data = Path(row.path).read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:               # storage corruption must never be served silently
        raise IOError(f"checksum mismatch for stored file {sha}")
    return data, row.mime
