# Team setup plan: fresh repo, shared context, parallel Phase 2

*Status: **DRAFT, awaiting the integrator's approval.** No GitHub or repo action happens before approval.*
*Author: integrator session, 2026-12-21. Evidence: `research/03_TEAM_AI_WORKFLOW_RESEARCH.md` and the Kartavya OS study (summarised in §10).*

## 0. Team and decisions this plan rests on

| Who | GitHub | Role | AI tool |
|---|---|---|---|
| Integrator (you) | drskittless | Owns the new repo. Sets up the repo, freezes contracts, reviews and merges every PR, owns shared files and memory, **creates the ground truth** | Claude Code |
| Dev A | rajatgupta8845 | Phase 2 **Lane A: marking engine & evaluation** | Claude Code |
| Dev B | parthmehrotra-py | Phase 2 **Lane B: workflow, API & UI (Demo A)** | **Codex** |

Decisions:
- K16: start a fresh **public** repo owned by drskittless. The old repo stays as the archive.
- K17: docs and shared memory live in the repo.
- K18: AGENTS.md is canonical in every folder, and CLAUDE.md imports it.
- K19: two lanes plus an integrator, contract-first.
- K20: CI only, no AI PR review.
- K21: data is shared as a zip, never committed.

These are recorded in `04_DECISIONS.md`.

## 1. Setup sequence (integrator session runs it after approval)

| # | Step | Who / agent | Output |
|---|---|---|---|
| S1 | **Create a fresh working copy.** `git archive restructure/phase1` into the new folder `the local KARMA workspace\karma`, then `git init -b main` there. The old `CBSE` folder and the old GitHub repo are left untouched as the archive | integrator, git-clerk (Sonnet) | New tree with no old history |
| S2 | **Move docs into the repo.** KARMA_DOCS becomes `docs/product/` (overview, workflow, status, roadmap, decisions, research, audit) and `docs/memory/` (see §5). Only `docs/team/` and `docs/memory/` are writable by lanes, and only under their own files | scribe (Sonnet) | `docs/` tree |
| S3 | **Pre-publication audit**, because the repo is public. Check for: secrets and tokens, personal paths, emails beyond git identity, CBSE PDFs or scans (copyright), student data, `.db`, model weights, `.claude/launch.json` and `settings.json` contents. Also decide whether the audit reports in `docs/product/audit/` go public (they describe security gaps in a non-deployed PoC; recommendation: keep, since nothing is deployed) | security-reviewer (Opus) | PASS/FAIL list; fixes before push |
| S4 | **Context files in every folder:** AGENTS.md + CLAUDE.md, per §3 | scribe (Sonnet) drafts from spec; architect (Opus) reviews against code | About 35 folders covered |
| S5 | **Agent definitions for both tools:** `.claude/agents/*.md` (canonical) and `.codex/agents/*.toml` (thin pointers), per §4 | scribe (Sonnet) | 8 roles |
| S6 | **Tooling:** `.mcp.json` (GitHub MCP, token from env), `.codex/config.toml`, `.gitattributes` (LF), `.editorconfig`, `uv` + `uv.lock` (Python 3.12 pinned), Node version pin + `package-lock.json`, `scripts/check.ps1` + `scripts/check.sh` (one command runs everything CI runs), `scripts/check_context_files.py`, `scripts/check_forbidden_files.py` | builder (Sonnet) | Reproducible environment |
| S7 | **GitHub automation:** `.github/workflows/ci.yml` (§6), `CODEOWNERS`, `pull_request_template.md`, issue templates (task, request, bug) | builder (Sonnet) | CI runs on every PR |
| S8 | **Contract freeze:** `karma/contracts/marking.py`, `scheme_adapter.py`, `FakeMarkingService` and contract/adapter tests, per PHASE2_SPLIT §3 and gap review | architect (Opus) designs, builder (Sonnet) writes | Both lanes can start on day 1 |
| S9 | **Verify locally.** Full `scripts/check` green: pytest, research tests, Alembic single head, frontend typecheck/test/build, golden snapshots, context-file check, forbidden-file check | builder (Sonnet) | Green baseline numbers recorded in `docs/memory/STATUS.md` |
| S10 | **Publish** (asks you first). `gh repo create drskittless/karma --public`, push `main`. Settings: squash-merge only, auto-delete merged branches. **Ruleset on `main`:** PR required; 1 approval; CODEOWNERS review; required status checks `backend`, `frontend`, `context`; linear history; no force-push or deletion. Implemented as two rulesets: checks/history (no bypass) and review (repo admin may bypass review only, so integrator PRs still need green CI) | integrator + git-clerk | Live repo |
| S11 | **GitHub Project "KARMA Phase 2":** board with Todo / In progress / In review / Done. Labels: `lane-a`, `lane-b`, `integrator`, `contract`, `request`, `deps`, `bug`. Create one issue per task in PHASE2_SPLIT §5 and assign Rajat/Parth | git-clerk (Sonnet) via `gh` | Issues #1…#N |
| S12 | **Invite** rajatgupta8845 and parthmehrotra-py with write access (asks you first) | integrator | Invites sent |
| S13 | **Archive the old repo:** you ask Rajat, its owner, to archive `rajatgupta8845/KARMA---Solutions-Team-project`, which makes it read-only. Nothing is deleted | you → Rajat | Old work preserved |
| S14 | **Onboarding:** you send `KARMA_DATA_SHARE.zip` + `.sha256` privately, never via the repo, and point each dev to `docs/team/ONBOARDING.md` and their lane prompt | you | Devs set up |

The held "Phase 2 planner" fork session on this laptop is **superseded** by the two lane prompts. Archive it, or use it as your integrator helper. Nothing is sent to it automatically.

## 2. Repository layout after setup

```
karma/            core rules (pure Python)        karma/contracts/   shared interfaces (integrator-owned)
karma_web/        FastAPI shell + routers          karma_ml/          model readers (ONNX/llama.cpp)
frontend/         React UI                         research/          experiments, not in app
tests/            pytest (+ golden snapshots)      eval/              measurement harness (new, Lane A)
scripts/          dev + ops scripts                docs/product/      product truth (from KARMA_DOCS)
docs/team/        how we work (rules below)        docs/memory/       shared memory (§5)
.claude/ .codex/ .github/  agent, tool and CI config  AGENTS.md + CLAUDE.md in every folder
```

## 3. Folder context files ("context in every folder")

**Why both files.** Claude Code loads a subfolder's `CLAUDE.md` on demand, the first time it reads or edits a file there; subagents inherit what the main session loaded. **Codex reads `AGENTS.md` only from the repo root down to the folder it was started in**, concatenated, closer files winning, 32 KiB total by default. Claude Code ignores AGENTS.md when a CLAUDE.md exists. Symlinks break on Windows and in Claude's Edit tool. So:

- **`AGENTS.md` is the single source of truth** in every source folder.
- **`CLAUDE.md` beside it contains exactly one line: `@AGENTS.md`.** Claude imports it with a relative path and forward slashes. CI fails if a CLAUDE.md contains anything else.
- **Root `AGENTS.md`** (≤150 lines, well under 32 KiB) carries the rules every agent needs. It also has the explicit instruction *"Before reading or editing files in a folder, open that folder's AGENTS.md and every AGENTS.md between it and the root."* That instruction is what makes Codex behave like Claude's on-demand loading. It ends with a **folder map** linking every folder's AGENTS.md.
- **Folder `AGENTS.md` template** (≤40 lines; never repeats its parent):

```
# <folder>: <one-line purpose>
Owner lane: A | B | integrator      Agent: builder-engine | builder-workflow | ...
## Owns          files in this folder and what each is for (one line each)
## Public API    the symbols other folders may import; everything else is private
## Depends on    folders/modules it may import (and must not)
## Invariants    rules that must never break here (e.g. "ambiguity is never 0")
## Do / Don't    concrete, folder-specific
## Test          exact command(s) that cover this folder
## Last verified <date> <commit>  (updated by whoever changes the folder's structure)
```

- **Coverage.** Every tracked directory except `.git`, `node_modules`, `dist`, `__pycache__`, `.pytest_cache`, `.venv`, `.worktrees`, `tests/golden/` data, `frontend/public` and similar pure-asset folders. Asset folders get a 3-line AGENTS.md: "data only, do not hand-edit, regenerated by X". Cross-lane integration tests and shared fixtures are integrator-owned as listed in OWNERSHIP. About 35 folders.
- **Keeping them true:**
  - `scripts/check_context_files.py`, run in CI, checks that both files exist in every listed folder, that CLAUDE.md is exactly `@AGENTS.md`, that every file named under "Owns" exists, and that every source file is named under some "Owns".
  - The PR template has a checkbox: "AGENTS.md updated for every folder whose files, API or rules changed".
  - Reviewers reject PRs that change structure without it.

## 4. Agent roles (Kartavya OS pattern, sized for 3 people)

Kartavya OS uses 13 domain agents plus an integrator. Each agent file has: Mission, Read first, You own / Not yours, Key behaviours, Tasks, Tests, Definition of done, Handoff, plus an OWNERSHIP table, a contracts folder and a requests log. We keep that skeleton but collapse it to 8 roles:

| Role (file name) | Claude model | Codex setting | Owns / does |
|---|---|---|---|
| `integrator` | Opus | high reasoning | Plans, contracts, OWNERSHIP, STATUS, merges. Never writes feature code |
| `architect` | Opus | high reasoning | Read-only design and diff review: correctness, replay determinism |
| `security-reviewer` | Opus | high reasoning | Read-only: permissions, uploads, egress, prompt injection from student text, secrets |
| `builder-engine` | Sonnet | default, medium | Lane A paths (PHASE2_SPLIT §2) |
| `builder-workflow` | Sonnet | default, medium | Lane B paths |
| `qa-tester` | Sonnet | default | Tests, fixtures, golden snapshots, acceptance tests for its lane |
| `scribe` | Sonnet | default | Docs, AGENTS.md updates, devlogs, from a given spec. Narrow briefs only |
| `git-clerk` | Sonnet | default | Branches, rebases, exact-file commits, PR creation via `gh` or the GitHub MCP |

No Haiku (K14).

- **Canonical definitions** are `.claude/agents/<role>.md`, with frontmatter `name`, `description`, `model` and `tools`.
- **Codex** gets `.codex/agents/<role>.toml` whose `developer_instructions` says *"Read and follow `.claude/agents/<role>.md` and the AGENTS.md chain for every folder you touch."* One source of truth, two tools.
- The exact Codex agent-file schema is **marked to verify at S5** against the installed Codex version.

## 5. Shared memory (in the repo, conflict-free by construction)

| File / folder | Writer | Rule |
|---|---|---|
| `docs/memory/STATUS.md` | integrator only | Current phase, lane status, blockers, next merges, baseline test numbers |
| `docs/memory/decisions/K###-slug.md` | anyone via PR; integrator approves | **One file per decision**, so there are never merge conflicts. `docs/memory/DECISIONS.md` is an index regenerated by a script |
| `docs/memory/devlog/<github-login>/<YYYY-MM-DD>.md` | each dev only in their own folder | Session notes: what was done, what is next, gotchas. Agents append here at the end of every session |
| `docs/team/OWNERSHIP.md` + `.github/CODEOWNERS` | integrator only | Path → lane. The most specific path wins |
| `docs/team/requests/REQ-###-slug.md` + GitHub issue labelled `request` | anyone | To ask another lane or the integrator for a change in a path you don't own. Never edit it yourself |
| `docs/team/handoffs/<issue#>.md` | lane | Optional for large PRs. Normally the PR description is the handoff |

Claude's per-user auto-memory and Codex's local memory stay personal. Anything the team must know goes into `docs/memory/` through a PR.

## 6. CI (`.github/workflows/ci.yml`)

Triggers: `pull_request`, `push` to `main`, `merge_group`. Concurrency cancels superseded runs. `permissions: contents: read`. Runs on `ubuntu-latest`, plus a weekly `windows-latest` job, because the devs are on Windows.

| Job | Steps |
|---|---|
| `backend` | `uv sync --frozen`; `pytest` (models skipped, `KARMA_RUN_MODELS` unset); `pytest research/tests`; Alembic: single head + upgrade on a fresh SQLite + downgrade -1/upgrade; golden snapshots (routes/OpenAPI/permissions) |
| `frontend` | `npm ci`; `npm run typecheck`; `npm test`; `npm run build` |
| `context` | `check_context_files.py`; `check_forbidden_files.py` (blocks `*.pdf`, `*.png/jpg` outside `tests/fixtures`, `*.db`, `*.onnx`, `*.gguf`, `*.safetensors`, `.env*`, files > 2 MB); CODEOWNERS syntax |

Model tests (`KARMA_RUN_MODELS=1`) run **locally only** and are reported in the PR description, because CI has no model weights.

## 7. GitHub MCP for both tools

- `.mcp.json` (committed, no secrets): server `github`, `"type":"http"`, URL `https://api.githubcopilot.com/mcp/`, header `Authorization: Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}`, toolsets `repos,issues,pull_requests,actions`.
- Each dev creates a **fine-grained PAT** limited to `drskittless/karma` (contents, issues, PRs: read/write; actions: read) and sets it as a user env var. The token is never written to a file.
- Codex: the matching `[mcp_servers.github]` in `.codex/config.toml`, **verified at S6** (the docs don't confirm the exact syntax).
- `gh` CLI remains the fallback.

## 8. Data and environment

- **Data:** `KARMA_DATA_SHARE.zip` (4.78 GB; sha256 alongside) is sent privately by the integrator. Unzip anywhere *outside* OneDrive (the app refuses OneDrive paths). Set `KARMA_DATA_DIR`. `docs/team/ONBOARDING.md` gives exact steps, and `scripts/check_models.py` verifies sha256 against the manifests.
- **Ground truth** (created by the integrator) lives in `KARMA_DATA/groundtruth/`. It is shared as a second small zip when ready, never in git. The format is in PHASE2_SPLIT §3.
- **Public-repo rule:** no CBSE PDFs, scans, student handwriting or ground-truth marks in git, ever. Fixtures are synthetic. This is enforced by `check_forbidden_files.py`.

## 9. Gap check (what could still go wrong, and the guard)

| Risk | Guard |
|---|---|
| Two devs edit the same file | OWNERSHIP + CODEOWNERS; lanes have disjoint paths; shared files are integrator-only (§5 of COLLABORATION) |
| Interface drift between lanes | Frozen `karma/contracts/marking.py` + `scheme_adapter.py` + contract tests both lanes run; changes only via a `contract` PR approved by all three |
| Two Alembic heads | Only Lane B writes migrations; CI single-head check |
| Lockfile conflicts | Only the integrator changes `pyproject.toml`, `uv.lock`, `package.json`, `package-lock.json`; lanes file a `deps` request |
| Golden snapshot churn | Only Lane B changes routes; the golden update rides in the same PR, with the integrator reviewing |
| Codex misses folder rules | Root AGENTS.md instruction to open each folder's AGENTS.md; the Codex prompt repeats it |
| Stale context files | CI context check + PR checkbox + reviewer rule |
| Windows line endings / paths | `.gitattributes` LF; `karma/paths.py` env-based paths; weekly Windows CI |
| Secrets or data in a public repo | Forbidden-file CI check; S3 audit; tokens only in env vars |
| Fake vs real marker mismatch at integration | Both implement the same Protocol; a contract test suite runs against both |
| Integrator becomes a bottleneck | Small PRs (≤400 changed lines); review within the same day; the lanes never wait on each other thanks to the fake service |
| Ground truth late | GT-1 starts at setup; GT-2 is due before the Day-4 measurement. Lane A builds on synthetic fixtures until the integrator supplies ground truth. If either set slips, X-2 is at risk. |

## 10. What we took from Kartavya OS, and what we changed

**Kept:**
- the agent-file skeleton;
- one owner per path;
- contracts published before consumers build;
- the append-only request log;
- branch per task;
- the merge checklist (ownership audit `git diff --stat main...branch`, full checks after every merge, send failures back to the owner);
- the CI concurrency pattern.

**Changed:**
- 13 agents become 8 roles;
- local merges become GitHub PRs + required CI + CODEOWNERS review;
- the single root CLAUDE.md becomes per-folder AGENTS.md;
- we add Codex, the GitHub MCP and a shared memory folder;
- no secrets in `launch.json`.
