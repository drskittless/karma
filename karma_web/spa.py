"""Built frontend (production): served from frontend/dist when it exists. Register after every API router."""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


def _mime(suffix: str) -> str:
    return {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png",
            ".ico": "image/x-icon", ".json": "application/json", ".woff2": "font/woff2"}.get(suffix, "text/plain")


def mount_spa(app: FastAPI) -> None:
    dist = DIST
    if dist.is_dir():
        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str, request: Request):
            if path == "api" or path.startswith("api/"):          # removed or unknown API paths (e.g. /api/gate4)
                raise HTTPException(404, "no such API endpoint")
            f = (dist / path).resolve()
            if path and f.is_file() and dist in f.parents:
                return Response(f.read_bytes(), media_type=_mime(f.suffix))
            return Response((dist / "index.html").read_bytes(), media_type="text/html")
