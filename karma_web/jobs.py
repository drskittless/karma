"""Durable document jobs. A per-database OS lock is released when its worker exits."""

from __future__ import annotations

import asyncio
import errno
import logging
import multiprocessing
import os
import signal
import time
from contextlib import asynccontextmanager, contextmanager, suppress
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import make_url

from karma_web.db import Document, DocumentJob, make_engine, make_sessionmaker
from karma_web.state import begin_write

MAX_ATTEMPTS = 3
POLL_SECONDS = 0.25
RETRY_SECONDS, MAX_RETRY_SECONDS = 0.5, 30.0  # wait after a failed start or a short-lived worker; doubles
HEALTHY_SECONDS = 10.0  # a worker that lived this long is restarted at once
logger = logging.getLogger(__name__)


def enqueue(s, document: Document) -> None:
    """Schedule within the same write transaction as the upload, rescan or manual request."""
    job = s.get(DocumentJob, document.id)
    if job is not None and job.running:
        job.rerun = True
    else:
        if job is None:
            s.add(DocumentJob(document_id=document.id))
        else:
            job.attempts = 0  # new work (a rescan, "Process again") gets its own three tries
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
        self.claim = None  # in a supervised worker: shared with the supervisor, the claimed document id or 0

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
                if self.claim is not None:
                    self.claim.value = pk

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
            if self.claim is not None:
                self.claim.value = 0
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
        context = multiprocessing.get_context("spawn")
        worker = claim = None
        started, failures = 0.0, 0
        try:
            while True:
                if worker is None or not worker.is_alive():
                    if worker is not None:
                        failures = failures + 1 if time.monotonic() - started < HEALTHY_SECONDS else 0
                        logger.warning("Document worker exited (%s); restarting", worker.exitcode)
                        worker.close()
                        worker = None
                        await _back_off(failures)
                    try:
                        claim = context.RawValue("q", 0)     # no lock: a killed worker must not leave one held
                        candidate = context.Process(target=_work, args=(self.settings, claim), name="karma-jobs",
                                                    daemon=True)
                        candidate.start()
                    except Exception:                        # e.g. out of memory: documents stay queued
                        failures += 1
                        logger.exception("Document worker could not start; trying again")
                        await _back_off(failures)
                        continue
                    worker, started = candidate, time.monotonic()
                await asyncio.sleep(POLL_SECONDS)
        finally:
            if worker is not None:
                self._stop(worker, claim)

    def _stop(self, worker, claim) -> None:
        """Stop the worker for a server shutdown; the job it was still running does not lose an attempt."""
        if worker.pid is None:  # never started
            return
        alive = worker.is_alive()  # a worker that already died on its own has used its attempt
        if alive:
            worker.terminate()
            worker.join(timeout=2)
            if worker.is_alive():
                worker.kill()
                worker.join()
        worker.close()
        if alive and claim.value:
            try:
                self._release(claim.value)
            except Exception:
                logger.exception("Could not return the attempt of interrupted job %s", claim.value)

    def _release(self, pk: int) -> None:
        deadline = time.monotonic() + 1  # Windows may free a killed process's lock slightly late
        while True:
            with _worker_lock(self.lock_path) as acquired:
                if acquired:
                    with self.Sessions.begin() as s:
                        begin_write(s)
                        job = s.get(DocumentJob, pk)
                        if job is None or not job.running:
                            return
                        d = s.get(Document, pk)
                        if d.status in ("queued", "processing"):  # not an outcome still waiting for its ack
                            job.attempts, job.running = max(0, job.attempts - 1), False
                            d.status, d.message = "queued", ""
                    return
            if time.monotonic() >= deadline:  # another server's worker holds it: leave its jobs alone
                return
            time.sleep(0.05)


async def _back_off(failures: int) -> None:
    if failures:
        await asyncio.sleep(min(RETRY_SECONDS * 2 ** min(failures - 1, 16), MAX_RETRY_SECONDS))


def _work(settings, claim=None) -> None:
    for name in ("SIGINT", "SIGBREAK"):  # Ctrl+C and Ctrl+Break reach the child too; only the supervisor stops it
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_IGN)
    engine = make_engine(settings.db_url)
    jobs = Jobs(make_sessionmaker(engine), settings)
    jobs.claim = claim
    parent = multiprocessing.parent_process()
    while parent.is_alive():
        if not jobs.run_one():
            time.sleep(POLL_SECONDS)
