"""Raw machine reading of an answer region (D20). Output is shown beside the ink for the examiner to confirm.

It is never a mark, never used by the shadow scorer until the examiner confirms it, and its accuracy on real
handwriting is unmeasured (docs/product/reference/HANDWRITING_SAMPLES.md). If the model is unavailable, manual transcription
keeps working.

run_inference loads and reads on one long-lived daemon thread per model name: PyTorch keeps helper threads and memory
for every calling thread, so a new thread per call grows the process without limit.
"""
from __future__ import annotations

import io
import queue
import threading
import time
from concurrent.futures import Future, wait
from contextlib import ExitStack, contextmanager
from functools import partial

_lock = threading.Lock()                       # guards loading (_models, _errors); held for the whole load
_models: dict[str, object] = {}
_errors: dict[str, str] = {}                   # last load failure per model, for status reports
_busy_lock = threading.Lock()
_busy: dict[str, threading.Lock] = {}          # one inference at a time per model
_workers: dict[str, tuple[threading.Thread, queue.SimpleQueue]] = {}     # guarded by _busy_lock

INFERENCE_TIMEOUT_S = 30.0                     # wait for a busy model
READ_TIMEOUT_S = 120.0                         # one interactive region read
LOAD_TIMEOUT_S = 300.0                         # first load of a model


class ReadingUnavailable(RuntimeError):
    pass


class ReadingBusy(ReadingUnavailable):
    """The model is busy with another reading for longer than the timeout (the API answers 503)."""


class ReadingTimedOut(ReadingUnavailable):
    """The model did not finish by the caller's deadline."""


def _model(name: str):
    with _lock:
        if name not in _models:
            try:
                from karma_ml.hwr.recognizers import RECOGNISERS
                from karma_web.config import Settings
                if name not in RECOGNISERS:
                    raise ValueError(f"unknown reader {name!r}; available: {', '.join(sorted(RECOGNISERS))}")
                _models[name] = RECOGNISERS[name](threads=Settings().hwr_threads)
            except Exception as e:                       # missing / altered files or packages: degrade, do not crash
                _errors[name] = f"{type(e).__name__}: {e}"
                raise ReadingUnavailable(f"handwriting model '{name}' unavailable: {e}") from e
            _errors.pop(name, None)
        return _models[name]


def maths_model(settings=None):
    """The maths reader (KARMA_MATHS_MODEL, default TexTeller). Raises ReadingUnavailable when off or missing."""
    from karma_web.config import Settings
    name = (settings or Settings()).maths_model
    if not name:
        raise ReadingUnavailable("maths reading is switched off (KARMA_MATHS_MODEL is empty)")
    return _model(name)


def _serve(jobs: queue.SimpleQueue) -> None:
    while True:
        job = jobs.get()
        job()
        job = None                                  # an idle worker keeps nothing of the last call


def _submit(name: str, job) -> None:
    """Queue a job on the model's worker thread, starting one if there is none or it has died."""
    with _busy_lock:
        thread, jobs = _workers.get(name, (None, None))
        if thread is None or not thread.is_alive():
            jobs = queue.SimpleQueue()
            thread = threading.Thread(target=_serve, args=(jobs,), name="karma-inference", daemon=True)
            thread.start()
            _workers[name] = thread, jobs
        jobs.put(job)


@contextmanager
def inference(name: str, timeout: float = INFERENCE_TIMEOUT_S):
    """Acquire the model lock for synchronous callers, with a bounded acquisition wait."""
    with _busy_lock:
        lock = _busy.setdefault(name, threading.Lock())
    if not lock.acquire(timeout=timeout):
        raise ReadingBusy(f"reading model '{name}' is busy; try again shortly")
    try:
        yield
    finally:
        lock.release()


def run_inference(name: str, fn, *args, timeout: float | None = None, wait_timeout: float | None = None):
    """Bound the caller's wait, keeping the model reserved until actual execution ends. With wait_timeout, waiting
    for the reservation has its own limit and `timeout` starts once it is acquired."""
    limit = INFERENCE_TIMEOUT_S if timeout is None else timeout
    deadline = time.monotonic() + limit
    reservation = ExitStack()
    result = Future()

    def run(future):                              # a parameter and the clean-up below: no cycle keeps fn or args
        nonlocal fn, args
        try:
            with reservation:
                if time.monotonic() >= deadline:
                    raise ReadingTimedOut(f"reading model '{name}' timed out")
                value = fn(*args)
        except BaseException as exc:
            future.set_exception(exc)
        else:
            future.set_result(value)
        finally:
            fn = args = future = None
    reservation.enter_context(inference(
        name, timeout=max(0, deadline - time.monotonic()) if wait_timeout is None else wait_timeout))
    if wait_timeout is not None:
        deadline = time.monotonic() + limit
    try:
        _submit(name, partial(run, result))
    except BaseException:
        reservation.close()
        raise
    if not wait([result], max(0, deadline - time.monotonic())).done or time.monotonic() >= deadline:
        raise ReadingTimedOut(f"reading model '{name}' timed out")
    try:
        return result.result()
    finally:
        result = None                             # a raised error would otherwise keep its own future alive


def _status(name: str) -> dict:
    if not name:
        return {"model": None, "state": "off"}
    m, err = _models.get(name), _errors.get(name)            # no lock: a status report must not wait for a load
    if m is not None:
        return {"model": getattr(m, "name", name), "state": "ready"}
    try:
        from karma_ml.hwr import recognizers as r
        if name not in r.RECOGNISERS:
            raise ValueError(f"unknown reader {name!r}; available: {', '.join(sorted(r.RECOGNISERS))}")
        cls = r.RECOGNISERS[name]
        reason = err or next((x for x in map(r.check_files, getattr(cls, "files", ())) if x), "")
    except Exception as e:
        return {"model": name, "state": "unavailable", "reason": f"{type(e).__name__}: {e}"}
    return {"model": name, "state": "unavailable" if reason else "not loaded", **({"reason": reason} if reason else {})}


def reader_status(settings=None) -> dict:
    """Text (KARMA_HWR_MODEL) and maths (KARMA_MATHS_MODEL) reader state for a health report, without loading a
    model: state is 'off', 'ready' (loaded), 'not loaded' (files present, loads on first use) or 'unavailable'
    (with a reason). Never raises."""
    from karma_web.config import Settings
    s = settings or Settings()
    return {"text": _status(s.hwr_model), "maths": _status(s.maths_model)}


def read_region(png: bytes, box: tuple[float, float, float, float], model_name: str, maths: bool = False) -> dict:
    """box = (x, y, w, h) as fractions of the page. Returns text, mean confidence and per-line readings.
    maths=True (maths reader): text is the linear form of each line where karma.scoring.latex supports it, else the
    raw LaTeX; `latex` holds the raw LaTeX lines."""
    if not model_name:
        raise ReadingUnavailable("machine reading is switched off (KARMA_HWR_MODEL is empty)")
    import numpy as np
    from PIL import Image
    img = Image.open(io.BytesIO(png)).convert("RGB")
    W, H = img.size
    x, y, w, h = box
    crop = img.crop((int(x * W), int(y * H), int((x + w) * W), int((y + h) * H)))
    if crop.width < 8 or crop.height < 8:
        raise ValueError("region too small to read")
    m = _models.get(model_name)
    if m is None:                                  # a first load must not use up the read limit
        m = run_inference(model_name, _model, model_name, wait_timeout=INFERENCE_TIMEOUT_S, timeout=LOAD_TIMEOUT_S)
    readings = run_inference(model_name, m.read, np.asarray(crop)[:, :, ::-1].copy(),
                             wait_timeout=INFERENCE_TIMEOUT_S, timeout=READ_TIMEOUT_S)
    conf = (sum(r.confidence for r in readings) / len(readings)) if readings else None
    if maths:
        from karma.scoring.latex import try_linear
        lines = [{"latex": r.text, "text": try_linear(r.text) or r.text, "confidence": round(r.confidence, 3),
                  "min_conf": None if r.min_conf is None else round(r.min_conf, 3)} for r in readings]
        return {"model": getattr(m, "name", model_name), "text": "\n".join(ln["text"] for ln in lines),
                "latex": "\n".join(ln["latex"] for ln in lines), "confidence": conf, "lines": lines}
    from karma_ml.hwr.recognizers import page_text
    return {"model": getattr(m, "name", model_name), "text": page_text(readings), "confidence": conf,
            "lines": [{"text": r.text, "confidence": round(r.confidence, 3)} for r in readings]}
