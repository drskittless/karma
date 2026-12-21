"""M18 Audit: append-only, hash-chained log. Tampering with any entry breaks verify()."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any, Mapping

GENESIS = "0" * 64


@dataclass(frozen=True)
class AuditEntry:
    seq: int
    timestamp: str
    actor: str
    action: str
    data: Mapping[str, Any]
    prev_hash: str
    hash: str


def _digest(seq: int, timestamp: str, actor: str, action: str, data: Mapping[str, Any], prev: str) -> str:
    body = json.dumps([seq, timestamp, actor, action, dict(data), prev], sort_keys=True, default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self) -> None:
        self._entries: list[AuditEntry] = []

    def append(self, actor: str, action: str, **data: Any) -> AuditEntry:
        seq = len(self._entries)
        prev = self._entries[-1].hash if self._entries else GENESIS
        ts = datetime.now(timezone.utc).isoformat()
        frozen = MappingProxyType(dict(data))
        entry = AuditEntry(seq, ts, actor, action, frozen, prev, _digest(seq, ts, actor, action, frozen, prev))
        self._entries.append(entry)
        return entry

    @property
    def entries(self) -> tuple[AuditEntry, ...]:
        return tuple(self._entries)

    def find(self, action: str | None = None, **match: Any) -> list[AuditEntry]:
        return [e for e in self._entries
                if (action is None or e.action == action)
                and all(e.data.get(k) == v for k, v in match.items())]

    def verify(self) -> bool:
        prev = GENESIS
        for i, e in enumerate(self._entries):
            if e.seq != i or e.prev_hash != prev:
                return False
            if _digest(e.seq, e.timestamp, e.actor, e.action, e.data, e.prev_hash) != e.hash:
                return False
            prev = e.hash
        return True
