# Path ownership

The most specific matching path wins. If a task needs a path outside its lane, use a request issue and wait for an integrator-approved change.

| Path | Owner | Notes |
|---|---|---|
| `karma/contracts/**` | Integrator | Frozen interfaces; changes require all three approvals |
| `karma/scoring/**`, `karma/automark/**`, `karma_ml/**`, `eval/**`, `research/**`, `scripts/groundtruth/**` | Lane A | Engine, readers and evaluation |
| `karma/capture/**`, `karma/marking/**`, `karma/export.py`, `karma/audit.py`, `karma/domain.py`, `karma/access.py` | Lane B | Workflow and marking UI/API integration |
| `karma_web/**` except `config.py`, `frontend/**` except package manifests | Lane B | Lane B owns route/OpenAPI changes and migrations |
| `karma_web/config.py` | Integrator | Both lanes add settings; request new settings via a `request` issue |
| `karma_web/migrations/**`, `tests/golden/**` | Lane B | Exclusive writer |
| `tests/engine/**`, `tests/test_scoring.py`, `tests/test_recognizers_lines.py`, `tests/test_latex_linear.py`, `tests/test_maths_limits.py` | Lane A | Engine tests |
| `tests/workflow/**`, other workflow-only `tests/test_*.py` | Lane B | Workflow tests |
| `tests/test_maths_stage.py`, `tests/test_texteller_reader.py`, `tests/conftest.py` | Integrator | Cross-lane tests/fixtures; keep stable consumer APIs explicit |
| `tests/test_paths.py` | Integrator | Validates shared data/app/model path configuration |
| `tests/contracts/**` | Integrator | Frozen contract tests |
| `karma/paths.py`, `karma/fixtures/**`, `scripts/**` except `scripts/groundtruth/**`, `.gitignore`, `.python-version`, `pyproject.toml`, `uv.lock`, all `requirements*.txt`, `frontend/package*.json`, `.node-version`, `.github/**`, `.claude/**`, `.codex/**`, `.mcp.json`, root context files | Integrator | Single-writer setup/tooling |
| `docs/team/**` except `requests/**` | Integrator | Team rules and prompts |
| `docs/memory/STATUS.md` | Integrator | Single writer |
| `docs/memory/decisions/**` | Anyone by PR | One file per decision; integrator approves |
| `docs/memory/devlog/rajatgupta8845/**` | Rajat | Lane A log |
| `docs/memory/devlog/parthmehrotra-py/**` | Parth | Lane B log |
| `docs/memory/devlog/drskittless/**` | Integrator | Integrator log |
| `docs/team/requests/**` | Request author | Append a request; do not edit the requested owned path |

Cross-lane tests are integrator-owned even when they exercise lane code. New tests should go into lane-specific folders whenever they can test a stable public API without sharing a file.

`.github/CODEOWNERS` mirrors this table. Every CODEOWNERS rule includes `@drskittless`, so a lane PR is approved by the integrator and an integrator PR by either lane developer. `scripts/check_codeowners.py` enforces this.
