# karma_web/routers: FastAPI routes grouped by domain.

Owner: Lane B (parthmehrotra-py).
Agent: see `.claude/agents/` for canonical roles.

## Owns
- `__init__.py`, `auth.py`, `capture.py`, `documents.py`, `exams.py`, `machine.py`, `marking.py`, `results.py`, `schemes.py`, `sheet_tester.py`, `system.py`, `users.py`

## Public API
- One `router` per module, included by `karma_web/api.py`. Handler names define OpenAPI operation IDs.
- `machine.py` exposes `POST /api/mark-question` to teachers and admins for standalone questions.
- `sheet_tester.py` is included only when `KARMA_SHEET_TESTER` is on, so the golden route list does not show it.

## Depends on
- `karma_web` deps/state/db and `karma` rules.

## Invariants
- Use permission dependencies and exam-scoped guards. Route/OpenAPI changes need reviewed golden updates.
- Admins edit `auto_mark` through exam metadata. Confirmed drawn or accepted answer regions may trigger automatic marking. Machine draft suggestions remain teacher decisions.
- Enqueue document work in the transaction that records its upload, final initial page, rescan, page turn or manual processing request. Inline mode drains after commit.
- Keep handler names stable. Preserve router inclusion order; mount the SPA catch-all last.
- Results exports and sign-off receipts use `karma.export.format_marks` at the output boundary.

## Test
- `uv run --frozen python -m pytest -q tests/test_route_inventory.py tests/test_web_api.py`

## Last verified
- 2026-12-22; owners checked against code.
