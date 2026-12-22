"""Run a local llama.cpp ``llama-server`` subprocess (CPU only, loopback only).

The binary and model resolve through ``karma.paths``; both can be overridden (tests do).
The process is always terminated, then killed after a grace period, when the context exits.
"""
from __future__ import annotations

import hashlib
import logging
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
from pathlib import Path
from typing import Sequence

from karma import paths
from karma_ml.llm.client import OPENER

log = logging.getLogger(__name__)

DEFAULT_MODEL_RELPATH = Path("qwen3-vl-4b") / "Qwen3VL-4B-Instruct-Q4_K_M.gguf"
HOST = "127.0.0.1"


class LlamaServerError(RuntimeError):
    """The llama-server process could not be found, started or made healthy."""


def default_binary() -> Path:
    return paths.llama_cpp_dir() / ("llama-server.exe" if os.name == "nt" else "llama-server")


def default_model() -> Path:
    return paths.models_dir() / DEFAULT_MODEL_RELPATH


_hash_ok: dict[tuple, bool] = {}  # (path, size, mtime_ns, sha) -> matches; each file is hashed once per process


def _manifest_row(rel: str) -> tuple[str, int] | None:
    """(sha256, bytes) for ``rel`` from MANIFEST.tsv, else MANIFEST_bakeoff.tsv (header row skipped)."""
    for name in ("MANIFEST.tsv", "MANIFEST_bakeoff.tsv"):
        manifest = paths.models_dir() / name
        if not manifest.is_file():
            continue
        for line in manifest.read_text(encoding="utf-8").splitlines()[1:]:
            f = line.split("\t")
            if len(f) >= 4 and f[0] == rel:
                return f[2].lower(), int(f[3])
    return None


def verify_model_file(model: Path) -> None:
    """Check ``model``'s size and SHA-256 against the models manifest; raise LlamaServerError on any mismatch."""
    try:
        rel = model.resolve().relative_to(paths.models_dir().resolve()).as_posix()
    except ValueError:
        raise LlamaServerError(f"model is outside the models folder, cannot verify it: {model}") from None
    row = _manifest_row(rel)
    if row is None:
        raise LlamaServerError(f"model {rel} has no row in MANIFEST.tsv or MANIFEST_bakeoff.tsv: {model}")
    sha, size = row
    st = model.stat()
    if st.st_size != size:
        raise LlamaServerError(f"model file size {st.st_size} != {size} in the manifest: {model}")
    key = (str(model.resolve()), st.st_size, st.st_mtime_ns, sha)
    if key not in _hash_ok:
        h = hashlib.sha256()
        with open(model, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        _hash_ok[key] = h.hexdigest() == sha
    if not _hash_ok[key]:
        raise LlamaServerError(f"model file sha256 differs from the manifest: {model}")


def free_port() -> int:
    """Ask the OS for a free loopback port (bind to port 0)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


class LlamaServer:
    """Context manager that runs ``llama-server`` on 127.0.0.1 with CPU-only inference.

    ``binary_args`` are inserted right after the binary (tests use it to run a Python script).
    The server loads the text model only; the multimodal projector is never loaded.
    Unless ``verify_model=False``, ``start`` first checks the GGUF's size and SHA-256 against the models manifest.
    """

    def __init__(self, model_path: str | Path | None = None, binary: str | Path | None = None, *,
                 ctx_size: int = 4096, threads: int | None = None, startup_timeout: float = 180.0,
                 stop_grace: float = 5.0, port: int | None = None, binary_args: Sequence[str] = (),
                 extra_args: Sequence[str] = (), verify_model: bool = True) -> None:
        self.binary = Path(binary) if binary is not None else default_binary()
        self.model_path = Path(model_path) if model_path is not None else default_model()
        self.ctx_size = ctx_size
        self.threads = threads
        self.startup_timeout = startup_timeout
        self.stop_grace = stop_grace
        self.port = port
        self.binary_args = list(binary_args)
        self.extra_args = list(extra_args)
        self.verify_model = verify_model
        self._proc: subprocess.Popen | None = None
        self._log = None  # temp file receiving stdout+stderr (a file cannot fill up and block the child)

    @property
    def base_url(self) -> str:
        if self.port is None:
            raise LlamaServerError("server has not been started")
        return f"http://{HOST}:{self.port}"

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    def command(self) -> list[str]:
        cmd = [str(self.binary), *self.binary_args, "-m", str(self.model_path), "--host", HOST, "--port", str(self.port),
               "-ngl", "0", "-c", str(self.ctx_size), "--no-mmproj", "--no-webui", "-np", "1"]
        if self.threads:
            cmd += ["-t", str(self.threads)]
        return cmd + self.extra_args

    def start(self) -> "LlamaServer":
        if self._proc is not None:
            raise LlamaServerError("server already started")
        if not self.binary.is_file():
            raise LlamaServerError(f"llama-server binary not found: {self.binary} (see docs/MODELS_AND_DATA.md)")
        if not self.model_path.is_file():
            raise LlamaServerError(f"model file not found: {self.model_path}")
        if self.verify_model:
            verify_model_file(self.model_path)
        if self.port is None:
            self.port = free_port()
        self._log = tempfile.TemporaryFile()
        try:
            self._proc = subprocess.Popen(self.command(), stdin=subprocess.DEVNULL, stdout=self._log, stderr=subprocess.STDOUT,
                                          cwd=str(self.binary.parent))
        except OSError as exc:
            self._close_log()
            raise LlamaServerError(f"could not start {self.binary}: {exc}") from exc
        log.info("llama-server started pid=%s port=%s", self._proc.pid, self.port)
        try:
            self._wait_healthy()
        except BaseException:
            self.close()
            raise
        return self

    def _wait_healthy(self) -> None:
        deadline = time.monotonic() + self.startup_timeout
        while True:
            code = self._proc.poll()
            if code is not None:
                raise LlamaServerError(f"llama-server exited with code {code} before becoming healthy.\n{self.log_tail()}")
            if self._health_ok():
                return
            if time.monotonic() >= deadline:
                raise LlamaServerError(f"llama-server not healthy after {self.startup_timeout:g}s.\n{self.log_tail()}")
            time.sleep(0.1)

    def _health_ok(self) -> bool:
        try:
            with OPENER.open(f"{self.base_url}/health", timeout=2) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def log_tail(self, max_bytes: int = 4000) -> str:
        """Last bytes of the server's combined output (stderr tail for error messages)."""
        if self._log is None or self._log.closed:
            return ""
        try:
            self._log.flush()
            size = self._log.seek(0, os.SEEK_END)
            self._log.seek(max(0, size - max_bytes))
            return self._log.read().decode("utf-8", "replace").strip()
        except (OSError, ValueError):
            return ""

    def close(self) -> None:
        proc, self._proc = self._proc, None
        try:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=self.stop_grace)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            elif proc is not None:
                proc.wait()
        finally:
            self._close_log()

    def _close_log(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None

    def __enter__(self) -> "LlamaServer":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.close()
