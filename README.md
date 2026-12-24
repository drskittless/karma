# Rubrica

Rubrica is a local CPU proof of concept for automated marking of CBSE answer books. The project was formerly called KARMA; the code packages (`karma`, `karma_web`, `karma_ml`) and `KARMA_*` settings keep the old name. The system marks only where measured confidence clears the target; teachers mark referred work and sign off, and an admin publishes. Student data and model weights stay outside this public repository, except the three listed in `research/karma_train/models/AGENTS.md`.

## Start here

- Developers: [team onboarding](docs/team/ONBOARDING.md)
- Collaboration and lane boundaries: [COLLABORATION](docs/team/COLLABORATION.md), [OWNERSHIP](docs/team/OWNERSHIP.md), [Phase 2 split](docs/team/PHASE2_SPLIT.md)
- Product requirements and decisions: [docs/product](docs/product/00_PROJECT_OVERVIEW.md)
- Current shared status: [docs/memory/STATUS.md](docs/memory/STATUS.md)

## Local checks

```powershell
scripts\check.ps1
```

The script runs backend and research pytest, a scratch-database migration round trip, frontend typecheck/tests/build, model-manifest validation when private data is configured, context-file checks and public-repository safety checks. It does not download model weights.

## Repository layout

| Path | Purpose |
|---|---|
| `karma/` | Pure marking, capture and contract rules |
| `karma_web/` | FastAPI workflow, database, routes and processing |
| `karma_ml/` | Local handwriting and maths readers |
| `frontend/` | React/TypeScript SPA |
| `research/` | Experiments; production code does not import it |
| `tests/` | Backend and contract tests, synthetic fixtures, golden snapshots |
| `scripts/` | Local checks and data/model tooling |
| `docs/product/` | Product overview, decisions, audit and research |
| `docs/team/` | Collaboration rules, onboarding, ownership and lane prompts |
| `docs/memory/` | Shared status, per-decision files and developer logs |

## Safety

Never commit scans, student handwriting, ground truth, PDFs, databases, model weights (except the three listed in `research/karma_train/models/AGENTS.md`), credentials or local environment files. See `docs/team/ONBOARDING.md` for private data setup.
