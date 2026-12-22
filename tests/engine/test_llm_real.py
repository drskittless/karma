"""Real llama.cpp + Qwen3-VL-4B (text only). Local only: set KARMA_RUN_MODELS=1."""
from __future__ import annotations

import os

import pytest

from karma_ml.llm import LlamaClient, LlamaServer
from karma_ml.llm.server import default_binary, default_model

pytestmark = pytest.mark.skipif(os.environ.get("KARMA_RUN_MODELS") != "1", reason="set KARMA_RUN_MODELS=1 to run real models")


def test_real_model_schema_constrained_answer():
    if not (default_binary().is_file() and default_model().is_file()):
        pytest.skip("llama-server binary or GGUF model not present in KARMA_DATA_DIR")
    schema = {"type": "object", "properties": {"answer": {"type": "integer"}}, "required": ["answer"]}
    with LlamaServer(ctx_size=2048, startup_timeout=300) as server:
        client = LlamaClient(server.base_url, timeout=300)
        assert client.health()
        data = client.complete_json("What is 2+3? Reply as JSON with an integer field named answer.", schema, max_tokens=24)
    assert isinstance(data["answer"], int)
    assert data["answer"] == 5
