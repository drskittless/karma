#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

uv run --frozen python -m pytest -q
uv run --frozen python -m pytest -q research/tests
uv run --frozen python scripts/check_migrations.py
(cd frontend && npm ci && npm run typecheck && npm test && npm run build)
uv run --frozen python scripts/check_models.py
uv run --frozen python scripts/check_context_files.py
uv run --frozen python scripts/check_codeowners.py
uv run --frozen python scripts/check_forbidden_files.py
uv run --frozen python scripts/build_decision_index.py --check
