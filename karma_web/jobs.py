"""Durable document jobs. A per-database OS lock is released when its worker exits."""

from __future__ import annotations

import asyncio
import errno
import logging
import multiprocessing
import os
import time
from contextlib import asynccontextmanager, contextmanager, suppress
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import make_url

from karma_web.db import Document, DocumentJob, make_engine, make_sessionmaker
from karma_web.state import begin_write

MAX_ATTEMPTS = 3
POLL_SECONDS = 0.25
logger = logging.getLogger(__name__)


def enqueue(s, document: Document) -> None:
    """Schedule within the same write transaction as the upload, rescan or manual request."""
    job = s.get(DocumentJob, document.id)
    if job is not None and job.running:
        job.rerun = True
    else:
        if job is None:
            s.add(DocumentJob(document_id=document.id))
        document.status, document.message = "queued", ""


@contextmanager
def _worker_lock(path: Path):
    # Keep the lock file in place so all contenders open the same file.
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            yield False
        else:
            yield True


class Jobs:
    def __init__(self, Sessions, settings) -> None:
        self.Sessions, self.settings, self.mode = Sessions, settings, settings.job_mode
        url = make_url(settings.db_url)
        path = Path(url.database).resolve()
        self.lock_path = path.with_name(path.name + ".jobs.lock")

    def after_commit(self, s, document: Document) -> None:
        """Inline mode drains the same queue before returning to the caller."""
        if self.mode == "inline":
            while (worked := self.run_one()) is not False:
                if worked is None:
                    time.sleep(POLL_SECONDS)
        s.refresh(document)

    def run_one(self) -> bool | None:
        """Return True for handled work, False for an empty queue, None if a worker owns the lock."""
        from karma_web.processing import process_document

        with _worker_lock(self.lock_path) as acquired:
            if not acquired:
                return None
            with self.Sessions.begin() as s:
                begin_write(s)
                job = s.scalars(select(DocumentJob).order_by(DocumentJob.document_id).limit(1)).first()
                if job is None:
                    return False
                pk = job.document_id
                if job.rerun:  # the old worker died, and there is newer work
                    job.attempts, job.rerun = 0, False
                if job.attempts >= MAX_ATTEMPTS:
                    d = s.get(Document, pk)
                    if d.status != "processed":  # it may have committed success before the worker exited
                        d.status, d.message = "failed", "document worker interrupted too many times"
                    s.delete(job)
                    return True
                job.attempts += 1
                job.running = True

            try:
                process_document(self.Sessions, self.settings, pk)
            except Exception:
                logger.exception("Document processing failed for job %s", pk)
                error = True
            else:
                error = False

            with self.Sessions.begin() as s:
                begin_write(s)
                job = s.get(DocumentJob, pk)
                if job is not None:  # exam deletion cascades to the job
                    d = s.get(Document, pk)
                    if job.rerun:
                        d.status, d.message = "queued", ""
                        job.running, job.rerun, job.attempts = False, False, 0
                    else:
                        if error:
                            d.status, d.message = "failed", "processing error; see the server log"
                        if d.status == "failed" and job.attempts < MAX_ATTEMPTS:
                            d.status, job.running = "queued", False
                        else:
                            s.delete(job)
            return True

    @asynccontextmanager
    async def lifespan(self, _app):
        if self.mode not in ("process", "thread"):
            yield
            return
        supervisor = asyncio.create_task(self._supervise())
        try:
            yield
        finally:
            supervisor.cancel()
            with suppress(asyncio.CancelledError):
                await supervisor

    async def _supervise(self) -> None:
        worker = None
        try:
            while True:
                if worker is None or not worker.is_alive():
                    if worker is not None:
                        logger.warning("Document worker exited (%s); restarting", worker.exitcode)
                        worker.close()
                    worker = multiprocessing.get_context("spawn").Process(
                        target=_work, args=(self.settings,), name="karma-jobs", daemon=True)
                    worker.start()
                await asyncio.sleep(POLL_SECONDS)
        finally:
            if worker is not None and worker.pid is not None:
                if worker.is_alive():
                    worker.terminate()
                    worker.join(timeout=2)
                    if worker.is_alive():
                        worker.kill()
                        worker.join()
                worker.close()


def _work(settings) -> None:
    engine = make_engine(settings.db_url)
    jobs = Jobs(make_sessionmaker(engine), settings)
    parent = multiprocessing.parent_process()
    while parent.is_alive():
        if not jobs.run_one():
            time.sleep(POLL_SECONDS)
