"""Client for a local llama-server: JSON-schema constrained completions at temperature 0.

Uses ``POST /completion`` with ``json_schema`` (grammar-constrained decoding). Output is parsed and checked
against the schema's required keys and types; invalid output is retried once, then ``LlmOutputError``.
Prompts hold untrusted student text: they are never logged above DEBUG.
"""
from __future__ import annotations

import json
import logging
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

log = logging.getLogger(__name__)

# Every HTTP call in karma_ml/llm goes through this opener: it ignores HTTP_PROXY/HTTPS_PROXY, so prompts never leave the machine.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")


class LlmError(RuntimeError):
    """Base class for local-LLM failures."""


class LlmTimeout(LlmError):
    """The server did not answer within the timeout."""


class LlmUnavailable(LlmError):
    """The server could not be reached or returned an HTTP error."""


class LlmOutputError(LlmError):
    """The model output was not valid JSON for the schema, even after the retry."""


_TYPES: dict[str, Any] = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    "null": lambda v: v is None,
}


def validate(value: Any, schema: dict, path: str = "$") -> str | None:
    """Minimal JSON-schema check (type, enum, const, required, properties, items, min/max). Returns an error or None."""
    if "const" in schema and value != schema["const"]:
        return f"{path}: expected {schema['const']!r}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{path}: not one of {schema['enum']!r}"
    types = schema.get("type")
    if types is not None:
        names = [types] if isinstance(types, str) else list(types)
        if not any(_TYPES.get(n, lambda _v: True)(value) for n in names):
            return f"{path}: expected {'/'.join(names)}"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"{path}: below minimum {schema['minimum']}"
        if "maximum" in schema and value > schema["maximum"]:
            return f"{path}: above maximum {schema['maximum']}"
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                return f"{path}: missing required key {key!r}"
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                err = validate(value[key], sub, f"{path}.{key}")
                if err:
                    return err
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(value):
            err = validate(item, schema["items"], f"{path}[{i}]")
            if err:
                return err
    return None


def _require_loopback(base_url: str) -> None:
    """Raise ValueError unless ``base_url`` is plain http to 127.0.0.1, [::1] or localhost (student data stays local)."""
    try:
        parts = urllib.parse.urlsplit(base_url)
        ok = (parts.scheme == "http" and parts.hostname in _LOOPBACK_HOSTS and parts.username is None
              and parts.password is None and parts.port != 0)
    except ValueError:
        ok = False
    if not ok:
        raise ValueError(f"llama-server base_url must be http on 127.0.0.1, [::1] or localhost, got {base_url!r}")


class LlamaClient:
    def __init__(self, base_url: str, timeout: float = 120.0) -> None:
        _require_loopback(base_url)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def health(self) -> bool:
        """True when the server answers GET /health with HTTP 200."""
        try:
            with OPENER.open(f"{self.base_url}/health", timeout=min(self.timeout, 5.0)) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def complete_json(self, prompt: str, schema: dict, *, max_tokens: int = 256, retries: int = 1) -> Any:
        """Return parsed JSON matching ``schema``. Invalid output is retried ``retries`` times (default once)."""
        last = "no attempt"
        for attempt in range(retries + 1):
            text = self._completion(prompt, schema, max_tokens)
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                last = f"invalid JSON ({exc.msg})"
            else:
                err = validate(data, schema)
                if err is None:
                    return data
                last = err
            log.warning("llm output rejected on attempt %d: %s", attempt + 1, last)
        raise LlmOutputError(f"model output did not match the schema after {retries + 1} attempts: {last}")

    def _completion(self, prompt: str, schema: dict, max_tokens: int) -> str:
        body = json.dumps({"prompt": prompt, "json_schema": schema, "temperature": 0, "n_predict": max_tokens,
                           "cache_prompt": True, "stream": False}).encode("utf-8")
        req = urllib.request.Request(f"{self.base_url}/completion", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        log.info("llm completion request: prompt_chars=%d max_tokens=%d", len(prompt), max_tokens)
        log.debug("llm prompt: %s", prompt)
        try:
            with OPENER.open(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (socket.timeout, TimeoutError) as exc:
            raise LlmTimeout(f"no response within {self.timeout:g}s") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise LlmTimeout(f"no response within {self.timeout:g}s") from exc
            raise LlmUnavailable(f"llama-server request failed: {exc.reason}") from exc
        except (OSError, ValueError) as exc:
            raise LlmUnavailable(f"llama-server request failed: {exc}") from exc
        content = payload.get("content") if isinstance(payload, dict) else None
        return content if isinstance(content, str) else ""
