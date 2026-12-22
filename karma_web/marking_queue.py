"""Background auto-marking: one worker marks one answer at a time.

The queue lives in memory only. After a restart it is empty and an unmarked question stays pending for the teacher.
Modes follow processing.Jobs (KARMA_JOB_MODE): "process" or "thread" (a background thread in the API process, not
in the document worker), "inline" (inside the request; tests) or "off" (never marks). A model read that hangs blocks
the queue; teachers can still mark."""
from __future__ import annotations

import queue
import threading
import traceback

from karma_web import autoscore
from karma_web.db import Booklet


class MarkingQueue:
    def __init__(self, Sessions, settings) -> None:
        self.Sessions, self.settings, self.mode = Sessions, settings, settings.job_mode
        self._lock = threading.Lock()
        # region id -> (booklet pk, question, revision, image the box was drawn on): waiting or running
        self._pending: dict[int, tuple[int, str, int, str | None]] = {}
        self._todo: queue.SimpleQueue[int | None] = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        if self.mode in ("process", "thread"):
            self._thread = threading.Thread(target=self._run, name="karma-marking", daemon=True)
            self._thread.start()

    def submit(self, booklet_pk: int, question_id: str, region_id: int, revision: int, view_sha: str | None = None) -> None:
        if self.mode not in ("process", "thread", "inline"):
            return
        with self._lock:
            if region_id in self._pending:
                return
            self._pending[region_id] = (booklet_pk, question_id, revision, view_sha)
        if self.mode == "inline":
            self._mark(region_id)
        else:
            self._todo.put(region_id)

    def waiting(self, booklet_pk: int) -> list[str]:
        """Question ids of this booklet that are waiting or being marked."""
        with self._lock:
            return sorted({qid for pk, qid, *_ in self._pending.values() if pk == booklet_pk})

    def close(self) -> None:
        """Finish what is queued, then stop the worker."""
        if self._thread:
            self._todo.put(None)
            self._thread.join(timeout=30)

    def _mark(self, region_id: int) -> None:
        try:
            with self.Sessions() as s:                      # its own session, never the request's
                booklet_pk, _, revision, view_sha = self._pending[region_id]
                autoscore.mark_confirmed_region(s, s.get(Booklet, booklet_pk), region_id, revision, self.settings, view_sha)
        finally:
            with self._lock:
                del self._pending[region_id]

    def _run(self) -> None:
        while (region_id := self._todo.get()) is not None:
            try:
                self._mark(region_id)
            except Exception:                               # one bad answer must never stop the worker
                traceback.print_exc()
