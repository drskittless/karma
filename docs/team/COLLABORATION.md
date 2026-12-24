# How we work together without breaking anything

*Applies to every human and every AI agent (Claude Code or Codex) working in this repo. When this file and an AGENTS.md disagree, this file wins. Changes go through a PR like any other file.*

## 1. The ten rules

1. **Anyone may edit any file. A lane says who leads an area, not who may change it.** `docs/team/OWNERSHIP.md` lists the leads.
   - Before you change files someone else leads, check that no open PR touches them. Name those files in your PR.
   - A `request` issue is optional. Use one to ask someone else to do the work.
2. **Contracts first, and frozen.** Lanes talk only through `karma/contracts/`. A contract change is its own PR, labelled `contract`, and is reviewed by the other lane, because both sides build on it. Every contract has tests that both the real and fake implementations must pass.
3. **One branch per issue, cut from fresh `main`.** Name it `<github-login>/<issue#>-<slug>`, e.g. `rajatgupta8845/12-llm-marker`. Keep branches short-lived (at most 1–2 days).
4. **Rebase on `origin/main` at least daily and before opening a PR.**
   - Commands: `git fetch origin && git rebase origin/main`.
   - The branch author resolves conflicts. Never resolve a conflict by deleting someone else's change; ask instead.
5. **Small PRs.** About 400 changed lines at most (generated files excluded). Each PR does one task and links its issue (`Closes #12`).
6. **Green locally before pushing.** `scripts/check.ps1` (Windows) or `scripts/check.sh` runs exactly what CI runs.
   - If you touched model code, also run `KARMA_RUN_MODELS=1` model tests and paste the result into the PR.
7. **Nothing merges red.** `main` is protected:
   - PR required, plus 1 approval from any other team member;
   - CI `backend`, `frontend` and `context` must be green;
   - squash merge only, linear history;
   - no force-push.
8. **Shared files.** Anyone may edit these, but in one open PR at a time, because they affect everyone:
   - `pyproject.toml`, `uv.lock`, all `requirements*.txt`, `frontend/package.json`, `frontend/package-lock.json`, `.node-version`;
   - `.github/**`, `CODEOWNERS`;
   - root `AGENTS.md`;
   - `karma/paths.py`, `karma/fixtures/**`;
   - `docs/team/**`;
   - `docs/memory/STATUS.md`;
   - `karma/contracts/**`;
   - `tests/conftest.py`, `tests/test_maths_stage.py`, `tests/test_texteller_reader.py`, `tests/test_paths.py` (shared fixtures/integration/config tests).
9. **Areas that clash easily.** Tell the lead before you change them:
   - Alembic migrations (`karma_web/migrations/versions/`), route/OpenAPI changes and `tests/golden/` are led by **Lane B**. Two branches that each add a migration will clash.
   - `eval/` and the model manifests are led by **Lane A**.
10. **Never commit data or secrets.** No PDFs, scans, student handwriting, ground-truth marks, `.db` files, model weights (except the three listed in `research/karma_train/models/AGENTS.md`), `.env`, or tokens. CI blocks them, but don't rely on it. The repo is public.

## 2. Daily loop for a developer (and their agent)

```
1. git fetch origin && git rebase origin/main         (or start a new branch from origin/main)
2. pick your next issue on the "KARMA Phase 2" board → move to In progress
3. agent: read root AGENTS.md → your lane prompt → AGENTS.md of each folder you'll touch → contract
4. plan (≤10 bullets) → you approve → build in small commits
5. scripts/check(.ps1|.sh) green; update AGENTS.md of folders whose files/API/rules changed
6. append docs/memory/devlog/<login>/<date>.md  (done / next / gotchas)
7. push, open PR with the template, move issue to In review
8. address review; squash-merge once approved and green; delete branch
```

## 3. Parallel agent work on one machine

- Use **git worktrees** so two agent tasks never share a working folder.
  - Command: `git worktree add ../karma-wt/<issue#> -b <login>/<issue#>-<slug> origin/main`. Claude Code users can run `claude --worktree <name>`.
- Inside one task, an agent may run subagents in parallel only on **disjoint file sets**. Never two writers on one file.
- Subagent model routing:
  - **Claude:** Opus for planning, design, review and security. Sonnet for building, docs and git. No Haiku.
  - **Codex:** high reasoning effort for planning and review; default for building.

## 4. Pull request checklist (also in the PR template)

- [ ] Linked issue; one task only; ≤ ~400 lines.
- [ ] Files another person leads are named in the PR, and no other open PR touches them.
- [ ] `scripts/check` green locally; CI green.
- [ ] Model tests run locally if model code changed (result pasted), or marked N/A.
- [ ] Tests added or updated for new behaviour; the contract tests pass.
- [ ] AGENTS.md updated for every folder whose files, API or rules changed.
- [ ] No data, secrets, weights (except the three allowed models, K27), PDFs or images (outside synthetic fixtures).
- [ ] Devlog entry written. Decision file added if a decision was made.

## 5. Merge checklist (whoever reviews)

1. **Overlap check:** run `git diff --stat origin/main...<branch>`. Make sure no other open PR changes the same files.
2. CI green. Read the diff. For any change to permissions, uploads, model inputs or contracts, run the `security-reviewer` / `architect` agent on it.
3. Squash-merge. If a later PR now conflicts, its author rebases.
4. After merging something that the other lane depends on, post on the issue and update `docs/memory/STATUS.md`.
5. If `main` ever goes red: revert first (`git revert <sha>` via PR), investigate after.

## 6. Conflict-free documentation

- One file per decision (`docs/memory/decisions/K###-slug.md`).
- One devlog folder per person.
- One request file per request.
- Shared indexes are generated, never hand-edited.
- STATUS is kept by the integrator; anyone may correct it.

## 7. When something is unclear

Do not guess product rules or another lane's interface. Ask in the issue. Until it's answered, build against the contract and the fake service.
