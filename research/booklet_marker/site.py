"""Local booklet marking site: upload a question paper, an answer scheme and student booklets; get marks per question.

    python -m research.booklet_marker.site [--port 8766] [--threads 6]

Listens on 127.0.0.1 only. Needs KARMA_TRAINED_DIR (a karma-data clone) and the handwriting models under
<KARMA_DATA_DIR>/models. Everything uploaded or produced is kept under <KARMA_DATA_DIR>/booklet_marker, never in the
repository. Trial models only: the teacher stays responsible for every mark.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import threading
import time
import uuid
from email import policy
from email.parser import BytesParser
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from karma import paths

from . import scheme as S

MAX_UPLOAD = 300 * 1024 * 1024
_ID = re.compile(r"^[0-9a-f]{32}$")
_REPO = Path(__file__).resolve().parents[2]


def store() -> Path:
    root = (paths.data_dir() / "booklet_marker").resolve()
    if root == _REPO or _REPO in root.parents:
        raise SystemExit(f"refusing to keep student data inside the repository: {root}")
    root.mkdir(parents=True, exist_ok=True)
    return root


def _fr(v) -> str | None:
    return None if v is None else str(Fraction(v))


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)[:60]


class Jobs:
    """Uploads, a single worker that marks one booklet at a time, and teacher decisions."""

    def __init__(self, root: Path, threads: int, marker_factory=None) -> None:
        self.root, self.threads = root, threads
        self.lock = threading.RLock()
        self.queue: queue.SimpleQueue = queue.SimpleQueue()
        self.marker_factory = marker_factory or self._default_marker
        self.status: dict[str, dict] = {}            # booklet id -> {"state", "message"}
        threading.Thread(target=self._work, daemon=True).start()
        for j in self.jobs():                          # finish jobs left unmarked when the site was stopped
            if any(b["state"] == "waiting" for b in j["booklets"]):
                self.queue.put(j["id"])

    # ---- storage --------------------------------------------------------------------------------------------
    def _job_dir(self, job: str) -> Path:
        if not _ID.match(job):
            raise KeyError(job)
        d = self.root / job
        if not d.is_dir():
            raise KeyError(job)
        return d

    def job(self, job: str) -> dict:
        return json.loads((self._job_dir(job) / "job.json").read_text(encoding="utf-8"))

    def jobs(self) -> list[dict]:
        out = []
        for d in sorted(self.root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if _ID.match(d.name) and (d / "job.json").is_file():
                out.append(self.summary(d.name))
        return out

    def summary(self, job: str) -> dict:
        j = self.job(job)
        for b in j["booklets"]:
            b.update(self.status.get(b["id"]) or {"state": "done" if self._result_path(job, b["id"]).is_file()
                                                  else "waiting", "message": ""})
            res = self.result(job, b["id"]) if b["state"] == "done" else None
            b["totals"] = res and res["totals"]
        return j

    def _result_path(self, job: str, booklet: str) -> Path:
        if not _ID.match(booklet):
            raise KeyError(booklet)
        return self._job_dir(job) / "results" / f"{booklet}.json"

    def result(self, job: str, booklet: str) -> dict:
        res = json.loads(self._result_path(job, booklet).read_text(encoding="utf-8"))
        res["totals"] = totals(res)
        return res

    def image(self, job: str, booklet: str, name: str) -> bytes:
        res = self.result(job, booklet)
        files = {q["image"] for q in res["questions"] if q.get("image")} | {u["image"] for u in res["unmatched"]}
        if name not in files:
            raise KeyError(name)
        return (self._job_dir(job) / "images" / booklet / name).read_bytes()

    def paper(self, job: str) -> bytes:
        return (self._job_dir(job) / "paper.pdf").read_bytes()

    # ---- upload ---------------------------------------------------------------------------------------------
    def create(self, scheme_bytes: bytes, paper: bytes | None, booklets: list[tuple[str, bytes]], title: str) -> str:
        questions = S.load(scheme_bytes)                       # refuse a bad scheme before anything is stored
        if not booklets:
            raise S.SchemeError("add at least one student booklet (PDF)")
        for name, data in booklets + ([("question paper", paper)] if paper else []):
            if not data.startswith(b"%PDF"):
                raise S.SchemeError(f"{name} is not a PDF")
        job = uuid.uuid4().hex
        d = self.root / job
        (d / "booklets").mkdir(parents=True)
        (d / "scheme.json").write_bytes(scheme_bytes)
        if paper:
            (d / "paper.pdf").write_bytes(paper)
        entries = []
        for name, data in booklets:
            bid = uuid.uuid4().hex
            (d / "booklets" / f"{bid}.pdf").write_bytes(data)
            entries.append({"id": bid, "name": (name or "booklet")[:120]})
        meta = {"id": job, "title": (title or "Untitled paper")[:120], "created": time.strftime("%Y-%m-%d %H:%M"),
                "paper": bool(paper), "questions": len(questions),
                "max_marks": _fr(sum((q.max_marks for q in questions), Fraction(0))), "booklets": entries}
        (d / "job.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        for b in entries:
            self.status[b["id"]] = {"state": "waiting", "message": "waiting to start"}
        self.queue.put(job)
        return job

    # ---- teacher decisions ----------------------------------------------------------------------------------
    def decide(self, job: str, booklet: str, question: str, marks) -> dict:
        with self.lock:
            path = self._result_path(job, booklet)
            res = json.loads(path.read_text(encoding="utf-8"))
            q = next((q for q in res["questions"] if q["question"] == question), None)
            if q is None:
                raise KeyError(question)
            if marks is None:
                q["teacher"] = None
            else:
                try:
                    m = Fraction(str(marks))
                except (ValueError, ZeroDivisionError):
                    raise ValueError("marks must be a number") from None
                if m < 0 or m > Fraction(q["max_marks"]) or (m * 2).denominator != 1:
                    raise ValueError(f"marks must be between 0 and {q['max_marks']} in steps of 0.5")
                q["teacher"] = str(m)
            path.write_text(json.dumps(res, indent=1), encoding="utf-8")
        return self.result(job, booklet)

    # ---- worker ---------------------------------------------------------------------------------------------
    def _default_marker(self):
        from karma_ml.trained import TrainedModels

        from .pipeline import BookletMarker
        return BookletMarker(TrainedModels(threads=self.threads), self.threads)

    def _work(self) -> None:
        while True:
            job = self.queue.get()
            try:
                self._run(job)
            except Exception as e:                             # keep serving; the job shows what went wrong
                for b in self.job(job)["booklets"]:
                    if self.status.get(b["id"], {}).get("state") in ("waiting", "running"):
                        self.status[b["id"]] = {"state": "failed", "message": f"{type(e).__name__}: {e}"}

    def _run(self, job: str) -> None:
        from .pipeline import BookletMarker  # noqa: F401  (import errors show on the page)
        d = self._job_dir(job)
        questions = S.load((d / "scheme.json").read_bytes())
        meta = self.job(job)
        problem = self._problem()
        if problem:
            for b in meta["booklets"]:
                self.status[b["id"]] = {"state": "failed", "message": problem}
            return
        marker = self.marker_factory()
        try:
            for b in meta["booklets"]:
                bid = b["id"]
                say = lambda msg, bid=bid: self.status.__setitem__(bid, {"state": "running", "message": msg})
                say("starting")
                try:
                    outcomes, unmatched = marker.mark((d / "booklets" / f"{bid}.pdf").read_bytes(), questions, say)
                except Exception as e:
                    self.status[bid] = {"state": "failed", "message": f"{type(e).__name__}: {e}"}
                    continue
                self._save(d, bid, outcomes, unmatched)
                self.status[bid] = {"state": "done", "message": ""}
        finally:
            marker.free()

    def _problem(self) -> str:
        if self.marker_factory != self._default_marker:
            return ""
        from karma_ml.trained import TrainedModels
        return TrainedModels().problem("region")

    def _save(self, d: Path, bid: str, outcomes, unmatched) -> None:
        img = d / "images" / bid
        img.mkdir(parents=True, exist_ok=True)
        qs = []
        for o in outcomes:
            name = f"q_{_safe(o.question)}.png" if o.image else ""
            if name:
                (img / name).write_bytes(o.image)
            qs.append({"question": o.question, "max_marks": _fr(o.max_marks), "status": o.status, "marks": _fr(o.marks),
                       "suggested": _fr(o.suggested), "reason": o.reason, "confidence": round(o.confidence, 3),
                       "pages": o.pages, "image": name, "teacher": None})
        um = []
        for i, r in enumerate(unmatched, 1):
            name = f"unmatched_{i}.png"
            (img / name).write_bytes(r.png)
            um.append({"page": r.page, "text": r.text[:120], "image": name})
        out = d / "results" / f"{bid}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps({"questions": qs, "unmatched": um}, indent=1), encoding="utf-8")


def totals(res: dict) -> dict:
    final, pending, n = Fraction(0), 0, {"auto": 0, "likely_right": 0, "likely_wrong": 0, "teacher": 0, "checked_by_teacher": 0}
    for q in res["questions"]:
        n[q["status"]] += 1
        if q.get("teacher") is not None:
            final += Fraction(q["teacher"]); n["checked_by_teacher"] += 1
        elif q["status"] == "auto":
            final += Fraction(q["marks"])
        else:
            pending += 1
    maximum = sum((Fraction(q["max_marks"]) for q in res["questions"]), Fraction(0))
    return {"marks": str(final), "max_marks": str(maximum), "pending": pending, **n}


def parse_form(content_type: str, body: bytes) -> dict[str, list[tuple[str, bytes]]]:
    msg = BytesParser(policy=policy.default).parsebytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    if not msg.is_multipart():
        raise ValueError("expected a multipart form")
    out: dict[str, list[tuple[str, bytes]]] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name:
            out.setdefault(name, []).append((part.get_filename() or "", part.get_payload(decode=True) or b""))
    return out


def handler(jobs: Jobs):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self'; "
                                 "style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json")

        def _local(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self._local():
                return self._json({"error": "local use only"}, 403)
            p = self.path.split("?")[0].strip("/").split("/")
            try:
                if p == [""]:
                    return self._send(200, PAGE.encode(), "text/html; charset=utf-8")
                if p == ["api", "jobs"]:
                    return self._json(jobs.jobs())
                if len(p) == 3 and p[:2] == ["api", "job"]:
                    return self._json(jobs.summary(p[2]))
                if len(p) == 4 and p[:2] == ["api", "result"]:
                    return self._json(jobs.result(p[2], p[3]))
                if len(p) == 5 and p[:2] == ["api", "image"]:
                    return self._send(200, jobs.image(p[2], p[3], p[4]), "image/png")
                if len(p) == 3 and p[:2] == ["api", "paper"]:
                    return self._send(200, jobs.paper(p[2]), "application/pdf")
            except (KeyError, FileNotFoundError):
                pass
            self._json({"error": "not found"}, 404)

        def do_POST(self):
            if not self._local() or self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
                return self._json({"error": "local use only"}, 403)
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_UPLOAD:
                return self._json({"error": "upload too large (300 MB at most)"}, 413)
            body = self.rfile.read(n)
            p = self.path.strip("/").split("/")
            try:
                if p == ["api", "jobs"]:
                    form = parse_form(self.headers.get("Content-Type", ""), body)
                    scheme = next((d for _, d in form.get("scheme", []) if d), None)
                    if not scheme:
                        return self._json({"error": "add the answer scheme (JSON)"}, 400)
                    paper = next((d for _, d in form.get("paper", []) if d), None)
                    booklets = [(f, d) for f, d in form.get("booklets", []) if d]
                    title = next((d.decode("utf-8", "replace") for _, d in form.get("title", [])), "")
                    return self._json({"job": jobs.create(scheme, paper, booklets, title.strip())})
                if len(p) == 4 and p[:2] == ["api", "decide"]:
                    req = json.loads(body or b"{}")
                    return self._json(jobs.decide(p[2], p[3], str(req.get("question", "")), req.get("marks")))
            except (S.SchemeError, ValueError) as e:
                return self._json({"error": str(e)}, 400)
            except (KeyError, FileNotFoundError):
                pass
            self._json({"error": "not found"}, 404)
    return H


PAGE = (Path(__file__).with_name("page.html")).read_text(encoding="utf-8") if Path(__file__).with_name("page.html").is_file() else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--threads", type=int, default=int(os.environ.get("KARMA_HWR_THREADS", "6")))
    a = ap.parse_args()
    jobs = Jobs(store(), a.threads)
    print(f"Booklet marking site: http://127.0.0.1:{a.port}  (data in {jobs.root})", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), handler(jobs)).serve_forever()


if __name__ == "__main__":
    main()
