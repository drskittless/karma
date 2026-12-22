# Who leads what

Anyone may edit any file. A lane says who leads an area, not who may change it. The lead knows the area best, so ask them first about big changes. The most specific matching path wins.

| Path | Lead | Notes |
|---|---|---|
| `karma/contracts/**` | Integrator | Frozen interfaces; the other lane reviews changes |
| `karma/scoring/**`, `karma/automark/**`, `karma_ml/**`, `eval/**`, `research/**`, `scripts/groundtruth/**` | Lane A | Engine, readers and evaluation |
| `karma/capture/**`, `karma/marking/**`, `karma/export.py`, `karma/audit.py`, `karma/domain.py`, `karma/access.py` | Lane B | Workflow and marking UI/API integration |
| `karma_web/**` except `config.py`, `frontend/**` except package manifests | Lane B | Lane B owns route/OpenAPI changes and migrations |
| `karma_web/config.py` | Integrator | Both lanes add settings |
| `karma_web/migrations/**`, `tests/golden/**` | Lane B | Tell Lane B before you change these |
| `tests/engine/**`, `tests/test_scoring.py`, `tests/test_recognizers_lines.py`, `tests/test_latex_linear.py`, `tests/test_maths_limits.py` | Lane A | Engine tests |
| `tests/workflow/**`, other workflow-only `tests/test_*.py` | Lane B | Workflow tests |
| `tests/test_maths_stage.py`, `tests/test_texteller_reader.py`, `tests/conftest.py` | Integrator | Cross-lane tests/fixtures; keep stable consumer APIs explicit |
| `tests/test_paths.py` | Integrator | Validates shared data/app/model path configuration |
| `tests/contracts/**` | Integrator | Frozen contract tests |
| `karma/paths.py`, `karma/fixtures/**`, `scripts/**` except `scripts/groundtruth/**`, `.gitignore`, `.python-version`, `pyproject.toml`, `uv.lock`, all `requirements*.txt`, `frontend/package*.json`, `.node-version`, `.github/**`, `.claude/**`, `.codex/**`, `.mcp.json`, root context files | Integrator | Setup and tooling |
| `docs/team/**` except `requests/**` | Integrator | Team rules and prompts |
| `docs/memory/STATUS.md` | Integrator | Anyone may correct it |
| `docs/memory/decisions/**` | Anyone by PR | One file per decision |
| `docs/memory/devlog/rajatgupta8845/**` | Rajat | Lane A log |
| `docs/memory/devlog/parthmehrotra-py/**` | Parth | Lane B log |
| `docs/memory/devlog/drskittless/**` | Integrator | Integrator log |
| `docs/team/requests/**` | Request author | Optional; asks someone else to do the work |

New tests should go into lane-specific folders whenever they can test a stable public API without sharing a file.

`.github/CODEOWNERS` lists all three people for every path, so any one of them can approve another's PR. Nobody can approve their own. `scripts/check_codeowners.py` checks the file.
