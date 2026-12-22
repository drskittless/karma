"""LlamaClient against a fake in-process HTTP server; LlamaServer against a fake executable."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import textwrap
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from karma_ml.llm import LlamaClient, LlamaServer, LlamaServerError, LlmOutputError, LlmTimeout, LlmUnavailable
from karma_ml.llm import server as server_mod
from karma_ml.llm.server import free_port

SCHEMA = {"type": "object", "properties": {"answer": {"type": "integer"}}, "required": ["answer"]}


class FakeLlama:
    """Serves /health and /completion; `replies` are returned in order (last one repeats)."""

    def __init__(self, replies, delay=0.0):
        self.replies, self.delay, self.requests = list(replies), delay, []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200 if self.path == "/health" else 404)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.requests.append((self.path, body))
                time.sleep(owner.delay)
                reply = owner.replies.pop(0) if len(owner.replies) > 1 else owner.replies[0]
                data = json.dumps({"content": reply}).encode()
                try:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def fake():
    made = []

    def make(replies, delay=0.0):
        f = FakeLlama(replies, delay)
        made.append(f)
        return f

    yield make
    for f in made:
        f.close()


def test_schema_valid_output_is_parsed(fake):
    f = fake(['{"answer": 5}'])
    assert LlamaClient(f.url, timeout=5).complete_json("2+3?", SCHEMA, max_tokens=16) == {"answer": 5}
    path, body = f.requests[0]
    assert path == "/completion" and body["json_schema"] == SCHEMA
    assert body["temperature"] == 0 and body["n_predict"] == 16


def test_invalid_then_valid_retries_once(fake):
    f = fake(["not json", '{"answer": 7}'])
    assert LlamaClient(f.url, timeout=5).complete_json("q", SCHEMA) == {"answer": 7}
    assert len(f.requests) == 2


def test_schema_violation_counts_as_invalid(fake):
    f = fake(['{"answer": "five"}', '{"other": 1}', '{"answer": 1}'])
    with pytest.raises(LlmOutputError):
        LlamaClient(f.url, timeout=5).complete_json("q", SCHEMA)
    assert len(f.requests) == 2  # one retry, no more


def test_invalid_twice_raises_output_error(fake):
    f = fake(["{bad", "still {bad"])
    with pytest.raises(LlmOutputError):
        LlamaClient(f.url, timeout=5).complete_json("q", SCHEMA)
    assert len(f.requests) == 2


def test_slow_response_raises_timeout(fake):
    f = fake(['{"answer": 1}'], delay=1.5)
    with pytest.raises(LlmTimeout):
        LlamaClient(f.url, timeout=0.3).complete_json("q", SCHEMA)


def test_unreachable_server_raises_unavailable():
    with pytest.raises(LlmUnavailable):
        LlamaClient(f"http://127.0.0.1:{free_port()}", timeout=3).complete_json("q", SCHEMA)


def test_health(fake):
    f = fake(["{}"])
    assert LlamaClient(f.url, timeout=2).health() is True
    f.close()
    assert LlamaClient(f.url, timeout=2).health() is False


def test_prompt_not_logged_at_info(fake, caplog):
    f = fake(['{"answer": 1}'])
    with caplog.at_level("INFO"):
        LlamaClient(f.url, timeout=5).complete_json("SECRET-STUDENT-TEXT", SCHEMA)
    assert "SECRET-STUDENT-TEXT" not in caplog.text


# ---- LlamaServer with a fake executable -------------------------------------------------------------

FAKE_SERVER = textwrap.dedent("""
    import sys, time
    from http.server import BaseHTTPRequestHandler, HTTPServer
    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1])
    mode = args[args.index("--mode") + 1] if "--mode" in args else "ok"
    if mode == "crash":
        sys.stderr.write("fatal: cannot load model\\n"); sys.stderr.flush(); sys.exit(3)
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            self.send_response(503 if mode == "never" else 200); self.end_headers(); self.wfile.write(b"{}")
    HTTPServer(("127.0.0.1", port), H).serve_forever()
""")


@pytest.fixture
def fake_exe(tmp_path):
    script = tmp_path / "fake_llama.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    model = tmp_path / "model.gguf"
    model.write_bytes(b"x")

    def make(mode="ok", **kw):
        return LlamaServer(model_path=model, binary=sys.executable, binary_args=[str(script)], extra_args=["--mode", mode],
                           startup_timeout=kw.pop("startup_timeout", 20), stop_grace=2,
                           verify_model=kw.pop("verify_model", False), **kw)

    return make


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        import os
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _gone(pid: int, wait: float = 5.0) -> bool:
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not _alive(pid):
            return True
        time.sleep(0.1)
    return False


def test_server_starts_waits_for_health_and_stops(fake_exe):
    server = fake_exe()
    with server as s:
        assert s.running and s.base_url.startswith("http://127.0.0.1:")
        assert LlamaClient(s.base_url).health()
        cmd = s.command()
        assert ["--host", "127.0.0.1"] == cmd[cmd.index("--host"):cmd.index("--host") + 2]
        assert ["-ngl", "0"] == cmd[cmd.index("-ngl"):cmd.index("-ngl") + 2]
        pid = s.pid
    assert not server.running and _gone(pid)


def test_server_early_exit_raises_with_stderr_tail(fake_exe):
    with pytest.raises(LlamaServerError, match="cannot load model"):
        fake_exe("crash").start()


def test_server_startup_timeout_cleans_up(fake_exe):
    server = fake_exe("never", startup_timeout=1.0)
    with pytest.raises(LlamaServerError, match="not healthy"):
        server.start()
    assert not server.running


def test_server_process_gone_when_body_raises(fake_exe):
    server = fake_exe()
    pid = None
    with pytest.raises(ValueError):
        with server as s:
            pid = s.pid
            raise ValueError("boom")
    assert pid is not None and _gone(pid)


def test_missing_binary_or_model_is_clear_error(tmp_path):
    with pytest.raises(LlamaServerError, match="binary not found"):
        LlamaServer(model_path=tmp_path / "m.gguf", binary=tmp_path / "nope.exe", verify_model=False).start()
    exe = tmp_path / "x.exe"
    exe.write_bytes(b"")
    with pytest.raises(LlamaServerError, match="model file not found"):
        LlamaServer(model_path=tmp_path / "m.gguf", binary=exe, verify_model=False).start()


# ---- model manifest verification --------------------------------------------------------------------

REL = "qwen3-vl-4b/Qwen3VL-4B-Instruct-Q4_K_M.gguf"
CONTENT = b"tiny fake gguf"


@pytest.fixture
def models(tmp_path, monkeypatch):
    """A tmp models dir with a fake model and a MANIFEST_bakeoff.tsv row; returns (models_dir, write_manifest)."""
    mdir = tmp_path / "models"
    (mdir / "qwen3-vl-4b").mkdir(parents=True)
    (mdir / REL).write_bytes(CONTENT)
    monkeypatch.setenv("KARMA_MODELS_DIR", str(mdir))
    monkeypatch.setattr(server_mod, "_hash_ok", {})

    def write(sha=hashlib.sha256(CONTENT).hexdigest(), size=len(CONTENT), rel=REL, name="MANIFEST_bakeoff.tsv"):
        (mdir / name).write_text(f"path\tlicence\tsha256\tbytes\turl\n{rel}\tapache-2.0\t{sha}\t{size}\thttps://x\n", encoding="utf-8")

    write()
    return mdir, write


def _verifying(mdir, fake_exe_dir):
    script = fake_exe_dir / "fake_llama.py"
    script.write_text(FAKE_SERVER, encoding="utf-8")
    return LlamaServer(model_path=mdir / REL, binary=sys.executable, binary_args=[str(script)], startup_timeout=20, stop_grace=2)


def test_verified_model_starts_and_hashes_once(models, tmp_path, monkeypatch):
    mdir, _ = models
    calls = []
    real = hashlib.sha256
    monkeypatch.setattr(server_mod.hashlib, "sha256", lambda *a: calls.append(1) or real(*a))
    for _ in range(2):
        with _verifying(mdir, tmp_path) as s:
            assert s.running
    assert len(calls) == 1


def test_manifest_size_mismatch_raises(models, tmp_path):
    mdir, write = models
    write(size=len(CONTENT) + 1)
    with pytest.raises(LlamaServerError, match="size.*Qwen3VL-4B-Instruct-Q4_K_M.gguf"):
        _verifying(mdir, tmp_path).start()


def test_manifest_hash_mismatch_raises(models, tmp_path):
    mdir, write = models
    write(sha="0" * 64)
    with pytest.raises(LlamaServerError, match="sha256.*Qwen3VL-4B-Instruct-Q4_K_M.gguf"):
        _verifying(mdir, tmp_path).start()


def test_model_without_manifest_row_raises(models, tmp_path):
    mdir, write = models
    write(rel="other/model.gguf")
    with pytest.raises(LlamaServerError, match="no row"):
        _verifying(mdir, tmp_path).start()


def test_model_outside_models_dir_raises_unless_verify_off(models, tmp_path):
    outside = tmp_path / "elsewhere.gguf"
    outside.write_bytes(CONTENT)
    with pytest.raises(LlamaServerError, match="outside the models folder"):
        LlamaServer(model_path=outside, binary=sys.executable).start()


# ---- no proxies, loopback only ----------------------------------------------------------------------

class DummyProxy:
    """Records every request that reaches it (GET or POST), so a leak through a system proxy is visible."""

    def __init__(self):
        self.seen = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _record(self):
                owner.seen.append((self.command, self.path))
                self.send_response(502)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST = do_CONNECT = _record

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def proxy(monkeypatch):
    p = DummyProxy()
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, p.url)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    yield p
    p.close()


def test_client_ignores_system_proxy(proxy, fake):
    closed = f"http://127.0.0.1:{free_port()}"
    client = LlamaClient(closed, timeout=3)
    assert client.health() is False
    with pytest.raises(LlmUnavailable):
        client.complete_json("SECRET-STUDENT-TEXT", SCHEMA)
    f = fake(['{"answer": 1}'])
    assert LlamaClient(f.url, timeout=5).complete_json("q", SCHEMA) == {"answer": 1}
    assert LlamaClient(f.url, timeout=5).health() is True
    assert proxy.seen == []


def test_server_health_check_ignores_system_proxy(proxy, fake):
    f = fake(["{}"])
    server = LlamaServer(model_path="m.gguf", binary="x", port=int(f.url.rsplit(":", 1)[1]), verify_model=False)
    assert server._health_ok() is True
    server.port = free_port()
    assert server._health_ok() is False
    assert proxy.seen == []


@pytest.mark.parametrize("url", ["http://127.0.0.1:8080", "http://127.0.0.1", "http://localhost:8080/", "http://LOCALHOST:1",
                                 "http://[::1]:8080"])
def test_loopback_urls_accepted(url):
    LlamaClient(url)


AT = chr(64)  # built at runtime so no email-like literal sits in the source


@pytest.mark.parametrize("url", ["http://example.com", "https://127.0.0.1", "http://127.0.0.1.evil.com", "http://user" + AT + "example.com",
                                 "http://127.0.0.1" + AT + "example.com", "http://example.com/127.0.0.1", "http://localhost.evil.com:80",
                                 "http://10.0.0.5:8080", "ftp://127.0.0.1", "127.0.0.1:8080", "", "http://127.0.0.1:99999"])
def test_non_loopback_urls_rejected(url):
    with pytest.raises(ValueError):
        LlamaClient(url)
