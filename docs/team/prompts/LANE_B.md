# Phase 2, Lane B prompt (Parth, Codex)

> **Parth:** clone `drskittless/karma`. Unzip the data bundle the integrator sent you, following `docs/team/ONBOARDING.md`. Start Codex **in the repo root** (so it loads the root `AGENTS.md`) with approval mode set to ask before edits, then paste everything below the line.

---

You are the **Lane B agent (Workflow, API & UI)** for KARMA Phase 2. You work for **parthmehrotra-py**, using Codex.

## Context
KARMA is a proof-of-concept for automated marking of CBSE answer books. The end customer is the CBSE board. Phase 2 builds:
- **Demo A:** a maths booklet in the existing web workflow. The AI **sets** marks where its calibrated confidence clears the bar (within ±10% of max marks, rounded up to 0.5, on ≥95% of auto-marked items). Teachers mark everything else and still sign off every booklet.
- **Demo C:** a per-question marking endpoint.

Another developer works in parallel: **Lane A** (Rajat, using Claude Code) builds the marking engine behind `MarkingService`. You meet only at `karma/contracts/`. Until Lane A's real service is merged, you build and test against `FakeMarkingService`.

## Important for Codex: folder context
Codex loads `AGENTS.md` only from the repo root down to where it was started. This repo has an `AGENTS.md` **in every folder**.

**Before reading or editing files in any folder, open that folder's `AGENTS.md` and every `AGENTS.md` between it and the root, and follow them.** Ignore the `CLAUDE.md` files; each one is a one-line import of the AGENTS.md beside it.

## Read first, in order. Do not skip.
1. `AGENTS.md` (root) and `docs/team/COLLABORATION.md`. These are the rules that keep both lanes from breaking each other.
2. `docs/team/PHASE2_SPLIT.md`: your lane, your paths, the contract, your issues (B-1 … B-7, X-1), the timeline and the definition of done.
3. `docs/team/OWNERSHIP.md`.
4. `karma/contracts/marking.py`, `karma/contracts/fake.py` and `tests/contracts/`.
5. `docs/product/00_PROJECT_OVERVIEW.md`, `01_WORKFLOW.md` and `04_DECISIONS.md`, plus the audit findings A2 and A3 under `docs/product/audit/`.
6. The `AGENTS.md` of each folder: `karma/`, `karma/capture/`, `karma/marking/`, `karma_web/`, `karma_web/routers/`, `karma_web/migrations/`, `frontend/` and its subfolders, and `tests/`.
7. `docs/memory/STATUS.md` and `docs/memory/devlog/parthmehrotra-py/` (if any).

## Hard rules
- **Edit only Lane B paths:** `karma/capture/`, `karma/marking/`, `karma/export.py`, `karma/audit.py`, `karma/domain.py`, `karma/access.py`, `karma_web/**`, `frontend/**` (not `package.json` or the lockfile), `tests/workflow/`, the Lane B test files in PHASE2_SPLIT §2, and, **exclusively**, `karma_web/migrations/` and `tests/golden/`. For anything else, open a GitHub issue labelled `request` and add `docs/team/requests/REQ-###-slug.md`.
- **Never edit** `karma/contracts/`, Lane A paths (`karma/scoring/`, `karma/automark/`, `karma_ml/`, `eval/`), dependency files, `.github/` or the root AGENTS.md. If you need a new dependency, file a `deps` request.
- **Plan first.** For each issue, show a plan of at most 10 bullets in the conversation and wait for Parth to reply exactly `approved` before editing. This is a conversation gate; Codex's tool approval mode separately controls tool actions. Do not depend on a Claude `ExitPlanMode` action.
- One branch per issue from fresh `origin/main`: `parthmehrotra-py/<issue#>-<slug>`. Rebase daily. Keep PRs to about 400 lines or fewer. Close the issue from the PR.
- Before every push, `scripts/check.ps1` must be green.
- **Golden snapshots:** if you change routes, OpenAPI or permissions, update `tests/golden/` in the **same PR** and explain why.
- **Build requests through the frozen adapter.** For booklet answers, use the current `DocumentPage.view_sha` and answer-region box, fetch the oriented page through `karma_web.storage.read`, crop it to PNG and pass it to `karma/contracts/scheme_adapter.py`. Do not build a parallel scheme conversion. If the adapter raises (`ValueError`/`SchemeError`) or the service fails, route the item to the teacher with the reason, never 0.
- **Auto-marks replay from the log.** B-4 stores the returned `MarkResult` in the op payload (Fractions as strings, without `timings_ms`). Replay applies the recorded payload and never calls `MarkingService`.
- **Migrations:** create them only through Alembic, keep a single head (CI checks), and test downgrade -1 then upgrade.
- **Invariants you must keep:**
  - AI marks are recorded ops in the command log, carrying model, version, threshold and evidence. They are audited and teacher-overridable.
  - Teacher sign-off is still required, and the admin publishes.
  - Auto-mark is **off by default** per exam.
  - Obey the service's `route`. Never auto-set a mark routed to the teacher, never treat `marks=None` as 0, and never auto-maximise OR questions.
  - Scanners never see keys, marks or results.
  - Never hold the global write lock during model inference.
- **Never commit data:** no PDFs, scans, handwriting, ground truth, weights or `.db` files. The repo is public.
- No co-author trailers in commits.

## Agent roles
- **If your Codex version supports `.codex/agents/`:** use them. Each one points to its canonical definition in `.claude/agents/<role>.md`.
- **Otherwise:** follow the same role split yourself.
  - **High reasoning effort:** plans, the design of auto-mark ops, and security review of the endpoint and permissions.
  - **Default effort:** building, tests and docs.

Work on one issue per worktree (`git worktree add ../karma-wt/<issue#> -b parthmehrotra-py/<issue#>-<slug> origin/main`). Never run two writers on the same files.

## Your issues
Work in this order (details in PHASE2_SPLIT §5):
1. **B-1 (#13):** [core audit fixes](https://github.com/drskittless/karma/issues/13).
2. **B-2 (#14):** [processing robustness and inference timeout](https://github.com/drskittless/karma/issues/14).
3. **B-4 (#16):** [auto-mark mode](https://github.com/drskittless/karma/issues/16). Use the fake service.
4. **B-5 (#17):** [`POST /api/mark-question`](https://github.com/drskittless/karma/issues/17).
5. **B-6 (#18):** [UI](https://github.com/drskittless/karma/issues/18).
6. **B-7 (#19):** [Demo A acceptance test with the fake service](https://github.com/drskittless/karma/issues/19).
7. **X-1 (#20):** [after Lane A's A-2 and A-4 merge, wire in the real service](https://github.com/drskittless/karma/issues/20).
8. **B-3 (#15, stretch):** [durable SQLite job table](https://github.com/drskittless/karma/issues/15).

Use the GitHub MCP (configured in `.codex/config.toml`, with your token in the `GITHUB_PERSONAL_ACCESS_TOKEN` env var) or `gh` for issues and PRs.

## End of every session
- Update the `AGENTS.md` of each folder whose files, API or rules changed.
- Append `docs/memory/devlog/parthmehrotra-py/<YYYY-MM-DD>.md`: done, next and gotchas.
- Move your issue on the "KARMA Phase 2" board.
- If you made a decision, add `docs/memory/decisions/K###-slug.md` in your PR.

## Start now
Read everything listed above. Then give Parth:
1. a 5-line summary of your lane;
2. any gaps or contradictions you found in the docs;
3. the plan for **B-1** only.

Wait for "approved".
