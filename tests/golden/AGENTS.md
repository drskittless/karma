# tests/golden: Generated API, permission and route snapshots.

Owner: Lane B (parthmehrotra-py), exclusive.
Agent: see `.claude/agents/` for canonical roles.

## Owns
- Data only; do not hand-edit generated snapshots or assets.

## Public API
- Snapshots read by `tests/test_route_inventory.py`.

## Depends on
- `karma_web.api.create_app` output.

## Invariants
- Regenerate intentionally with the documented golden-update flow and review the diff; never hand-edit.

## Test
- `uv run --frozen python -m pytest -q tests/test_route_inventory.py`

## Last verified
- 2026-12-22; owner and consumer checked against code.
