"""Golden snapshots of the HTTP surface: routes, OpenAPI document and per-handler permission checks.

A refactor of karma_web must leave all three unchanged. Regenerate deliberately with KARMA_UPDATE_GOLDEN=1.
"""
import ast
import difflib
import inspect
import json
import os
import textwrap
from pathlib import Path

import pytest

from karma_web.api import create_app
from karma_web.config import Settings

GOLDEN = Path(__file__).parent / "golden"
UPDATE = os.environ.get("KARMA_UPDATE_GOLDEN") == "1"
SPA_PATH = "/{path:path}"                       # only present when frontend/dist exists: covered by its own test
GUARDS = {"need", "assigned", "open_exam", "exam_for", "booklet_or_404", "region_for", "marking_state", "doc_or_404"}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    d = tmp_path_factory.mktemp("golden")
    return create_app(Settings(app_dir=d, database_url="", render_dpi=72, session_hours=1, max_upload_mb=20,
                               hwr_model="", job_mode="off", allowed_origins=("http://localhost:5173",)))


def _flat(routes):
    """Routes with include_router() expanded (FastAPI keeps included routers as lazy objects)."""
    for r in routes:
        if type(r).__name__ == "_IncludedRouter":
            yield from _flat(r.effective_candidates())
            yield from _flat(r.effective_low_priority_routes())
        else:
            yield r


def _routes(app) -> list:
    out = [[r.path, sorted(getattr(r, "methods", None) or []), r.name, getattr(r, "include_in_schema", True)]
           for r in _flat(app.routes) if r.path != SPA_PATH]
    return sorted(out, key=lambda x: (x[0], x[1], x[2]))


def _is_role_attr(n) -> bool:
    return isinstance(n, ast.Attribute) and n.attr == "role" and isinstance(n.value, ast.Name) and n.value.id == "u"


def _permissions(app) -> dict:
    out = {}
    for r in _flat(app.routes):
        if getattr(r, "endpoint", None) is None or not hasattr(r, "dependant") or r.path == SPA_PATH:
            continue
        tree = ast.parse(textwrap.dedent(inspect.getsource(r.endpoint)))
        need, guards, roles = [], [], []
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in GUARDS:
                guards.append(n.func.id)
                if n.func.id == "need" and len(n.args) > 1 and isinstance(n.args[1], ast.Constant):
                    need.append(n.args[1].value)
            if isinstance(n, ast.Compare) and any(_is_role_attr(x) for x in ast.walk(n)):
                roles.append(ast.unparse(n))
        key = f"{','.join(sorted(r.methods))} {r.path}"
        out[key] = {"handler": r.name, "need": need, "role_checks": roles, "guards": sorted(set(guards))}
    return dict(sorted(out.items()))


def _check(name: str, data) -> None:
    text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    path = GOLDEN / name
    if UPDATE:
        path.write_text(text, encoding="utf-8", newline="\n")
        return
    want = path.read_text(encoding="utf-8")
    if text != want:
        diff = "".join(list(difflib.unified_diff(want.splitlines(True), text.splitlines(True), "golden", "now"))[:80])
        pytest.fail(f"{name} changed (regenerate only on purpose, KARMA_UPDATE_GOLDEN=1):\n{diff}")


def test_routes_unchanged(app):
    _check("routes.json", _routes(app))


def test_openapi_unchanged(app):
    _check("openapi.json", app.openapi())


def test_permissions_unchanged(app):
    _check("permissions.json", _permissions(app))
