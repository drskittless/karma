# Team AI Workflow Research (2-3 devs, Claude Code + Codex, GitHub)

Researched 2026-12-21. Status tags: [V] = verified in an official page fetched today; [C] = community/third-party source; [U] = unverified / from general knowledge, check before relying on it.

---

## A. Folder-level ("nested") context files

Terminology: there is no single standard name. Official docs call it "per-directory CLAUDE.md" / "nested AGENTS.md". "Folder-based architecture" is informal [U]. The pattern is: root file = repo-wide rules; each subsystem folder has a small file with that subsystem's rules; the agent loads the nearest ones as it works.

Verified guidance (Anthropic, large-codebases page, fetched 2026-12-21) [V]:
- Two levels is the common split: root CLAUDE.md for "coding standards and commit conventions"; per-subdirectory CLAUDE.md for "conventions specific to that area's stack". Commit them; "each directory's owner typically maintains its file".
- Example content of a subdirectory file is 3 imperative lines: how to set up env, which query builder/library to use, "never edit a migration after it has merged". I.e. rules, commands and traps, not narrative.
- Keep current: (1) review CLAUDE.md edits in PRs like docs; (2) revisit after major model releases and delete workarounds; (3) a `Stop` hook receives the session transcript path, so a script can propose CLAUDE.md updates while the gap is fresh.
- Size: "target under 200 lines per CLAUDE.md file"; longer = more context, lower adherence. Imports do NOT reduce context cost (imported files load with the importer). Move part-of-codebase instructions to path-scoped `.claude/rules/`. Be specific/verifiable ("API handlers live in `src/api/handlers/`" not "keep files organized"). Contradicting instructions get picked arbitrarily, so audit nested files periodically (`/doctor` prompt audit covers CLAUDE.md, CLAUDE.local.md, AGENTS.md, rules, skills, agents).
- Per-directory CLAUDE.md vs `.claude/rules/paths:`: per-directory file lives next to the code and is versioned with it (use when directory owners maintain conventions); rules are central (use when one rule spans scattered paths).
- When layering stops scaling: move reference material to skills (on demand) or plugins.

Community / AGENTS.md ecosystem [C]:
- agents.md site (via search summary): closest AGENTS.md to the edited file takes effect; explicit chat prompts override; recommended pattern = root file for shared material + nested files per package; OpenAI's main repo reportedly has 88 AGENTS.md files. "Closest wins" describes conflicts only: ancestors are still read and concatenated in Codex and Claude Code.
- Recurring advice across guides: root = workspace tooling, cross-package import rules, commit conventions, "never commit secrets"; nested files short (~60-150 lines), do not repeat the root; delete stray rules files in subdirectories that might shadow AGENTS.md in "first match wins" tools (e.g. Zed, per a third-party comparison [U]).
- Sources: mintlify-hosted agents.md docs, flaviocopes.com monorepo guidance, Datadog dev.to post (see Sources). I did not deep-read these; treat as corroboration only.

Recommended content template per folder (synthesis, [U] opinion):
1. One-line purpose of the folder. 2. Owner/lane (who may edit). 3. Public interface / files others depend on (link, do not copy code). 4. Commands to test this folder. 5. Invariants and "never do" traps. 6. Pointer to parent and to the relevant docs. Target 20-60 lines. No status, no TODOs, no copied signatures (these go stale).

Anti-staleness checklist: (a) CI script that fails if a folder with code has no context file or file exceeds N lines; (b) CI link-check of paths named in context files; (c) PR template checkbox "context file updated or n/a"; (d) CODEOWNERS on context files = folder owner; (e) put volatile facts (status, task lists) in docs/ memory, not in folder files.

---

## B. Claude Code memory loading (exact rules) [V]

Source: https://code.claude.com/docs/en/memory (fetched 2026-12-21).

- Launch-time: CLAUDE.md and CLAUDE.local.md from the current working directory AND every parent directory up to (not including) the filesystem root are loaded at launch. All files are concatenated, not overridden; ordered highest directory first, working directory last; within a directory CLAUDE.local.md is appended after CLAUDE.md.
- Subdirectories BELOW the cwd: NOT loaded at launch. "Claude Code loads each one once Claude reads, writes, or edits another file in that subdirectory." Counts a Bash read like `cat`/`head` on a single file. Loaded once per session. Example from docs: start in `shop/api/` -> at launch `shop/CLAUDE.md`, `shop/api/CLAUDE.md`, `shop/api/CLAUDE.local.md`; later `shop/api/tests/CLAUDE.md` on first file touch there.
- Starting from repo root: root only at launch; every subtree file on demand. Starting from a subdirectory: that dir and parents at launch.
- Subagents (https://code.claude.com/docs/en/sub-agents): non-fork subagents start fresh but their initial context includes "every level of the CLAUDE.md hierarchy the main conversation loads" (user, project, local, managed, AGENTS.md loaded as project instructions). Built-in Explore, Plan and web-fetch agents SKIP the CLAUDE.md hierarchy and skip git status; a custom agent with `omitClaudeMd` loads only managed policy files. For Explore/Plan/omitClaudeMd agents, "a subdirectory's CLAUDE.md and matching path-scoped rules still load when the subagent works with files there" (on demand). Caveat: a subagent running in its own worktree (default location `.claude/worktrees/`) takes its instruction files from the main conversation and does NOT load the worktree-root CLAUDE.md/rules, even if they differ on that branch.
- Imports: `@path/to/file` anywhere in CLAUDE.md. Relative paths resolve relative to the file containing the import (not cwd). Recursive imports allowed, "maximum depth of four hops". On Windows write forward slashes (`@[redacted local machine path]`) - backslashes do not load. Spaces need a backslash before each space; quoted paths are not imported. Imports inside code spans/fenced blocks are skipped (wrap a literal `@x` in backticks). Imports resolving outside the working directory are "external": first interactive session shows an approval dialog; decline = disabled.
- CLAUDE.local.md: project root, personal, gitignore it. Loaded alongside CLAUDE.md. Gitignored file exists only in the worktree where created; to share across worktrees import a home-dir file from CLAUDE.md (`@~/.claude/my-project-instructions.md` style; external-import approval applies).
- `.claude/rules/`: all `.md` discovered recursively. No frontmatter = loaded at launch like `.claude/CLAUDE.md`. Frontmatter `paths:` (YAML list of globs, e.g. `"src/api/**/*.ts"`) = loaded when Claude Read/Write/Edits (or cat/head) a matching file. A subdirectory's `.claude/rules/` loads on demand like its CLAUDE.md. Symlinks pointing outside the working directory are treated as external imports (path-scoped ones only load after approval).
- Locations: project `./CLAUDE.md` or `./.claude/CLAUDE.md` (team, via git); user `~/.claude/CLAUDE.md` and `~/.claude/rules/` (personal, all projects); managed policy CLAUDE.md (org, cannot be excluded); local `./CLAUDE.local.md`. Auto memory (Claude-written, per repo, shared across worktrees of the repo) is separate: first 200 lines or 25KB of its MEMORY.md load each session.
- Size guidance: under 200 lines per file; the 200-line/25KB limit above is for auto-memory MEMORY.md.
- `claudeMdExcludes` (any settings layer, glob on absolute paths, arrays merge) skips specific CLAUDE.md files.
- `--add-dir` directories: CLAUDE.md/rules only load if env `CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD=1`; `additionalDirectories` setting never loads them.
- AGENTS.md in Claude Code: reads AGENTS.md natively (requires v2.1.277+) ONLY when there is no CLAUDE.md/.claude/CLAUDE.md/CLAUDE.local.md in the cwd or above. If both exist, CLAUDE.md files only. Setting "Project instructions" = `claude-md-and-agents-md` loads both (skips duplicates already loaded via import/symlink). Claude does not read `AGENTS.local.md`, `AGENTS.override.md` or `.agents/`. Subdirectory AGENTS.md loads on demand only when that subdirectory has no CLAUDE.md of its own.

Implication for KARMA: a folder CLAUDE.md is only auto-read when an agent touches a file in that folder (or launches there). That matches the "traverse into subfolder and gain context" goal. Subagents spawned from the main session inherit root-level files but get nested ones the same on-demand way.

---

## C. OpenAI Codex instruction files, subagents, MCP

Sources: https://learn.chatgpt.com/docs/agent-configuration/agents-md (developers.openai.com/codex/guides/agents-md 308-redirects here), fetched 2026-12-21 [V].

AGENTS.md discovery:
- Global: `~/.codex` (or `$CODEX_HOME`): `AGENTS.override.md` if present else `AGENTS.md`; only first non-empty file at that level.
- Project: starts at project root and walks DOWN to the cwd; in each directory checks `AGENTS.override.md`, then `AGENTS.md`, then names in `project_doc_fallback_filenames`; at most ONE file per directory. Stops at the current directory.
- Concatenated root-to-cwd with blank lines; closer files appear later so they "override" earlier guidance. Empty files skipped. Loading stops once combined size hits `project_doc_max_bytes`, default 32 KiB. Config example: `project_doc_fallback_filenames = ["TEAM_GUIDE.md", ".agents.md"]`, `project_doc_max_bytes = 65536` in `~/.codex/config.toml`. Restart Codex after change.
- Does Codex read CLAUDE.md? The page does not say it does by default. Filenames not in the fallback list are ignored. So CLAUDE.md is read only if you add it via `project_doc_fallback_filenames = ["CLAUDE.md"]` [inference from docs; not explicitly confirmed]. Note one file per directory: AGENTS.md wins over CLAUDE.md in the same directory.
- Important: Codex discovery at launch walks root -> cwd. Nested files below cwd are not loaded unless you launch there (the page does not describe on-demand subtree loading; treat as [U]). Launch Codex from the folder you are working in, or keep root AGENTS.md as an index that points to folder files.

Single source of truth options:
1. AGENTS.md canonical in each folder + sibling `CLAUDE.md` containing only `@AGENTS.md` (plus any Claude-only lines below it). Anthropic documents this exact pattern [V]; it works on Windows and for subagents; Claude's AGENTS.md dedup (`claude-md-and-agents-md` mode) avoids double reads.
2. Symlink `ln -s AGENTS.md CLAUDE.md`: NOT recommended with Windows contributors. Per Anthropic docs [V]: on Windows symlinks need Administrator/Developer Mode and Git checks a committed symlink out as a plain one-line text file unless `core.symlinks` is enabled; also Claude's Edit/Write tools refuse to write through symlinks.
3. Claude-native: CLAUDE.md canonical, Codex configured with fallback filename "CLAUDE.md" (works only in directories with no AGENTS.md).
Recommendation for a Windows team using both: option 1. Caveat: Claude subdirectory `CLAUDE.md` containing `@AGENTS.md` costs one extra file per folder; acceptable. Add a CI check that every folder with AGENTS.md has a CLAUDE.md whose first line is `@AGENTS.md` (or only one of them exists).

Codex subagents (https://learn.chatgpt.com/docs/agent-configuration/subagents) [V]: custom agents are standalone TOML files in `.codex/agents/` (project) or `~/.codex/agents/` (personal); required fields `name`, `description`, `developer_instructions`; optional `model`, `model_reasoning_effort`, etc. Built-ins: `default`, `worker`, `explorer`. Concurrency `agents.max_concurrent_threads_per_session` (legacy `agents.max_threads`). Subagents inherit the parent's sandbox/approval; a custom agent file cannot set `sandbox_mode`, `approval_policy`, `mcp_servers`. Nesting depth not documented. So Claude `.claude/agents/*.md` and Codex `.codex/agents/*.toml` are separate files; keep a single role spec in docs and generate or hand-mirror both.

Codex MCP (https://learn.chatgpt.com/docs/extend/mcp?surface=cli) [V]: user config `~/.codex/config.toml`; project config `.codex/config.toml` applies only to trusted projects. `[mcp_servers.<name>]`. STDIO: `command`, `args`, `env`, `env_vars` (forward named vars), `cwd`. HTTP: `url`, `bearer_token_env_var`, `http_headers`, `env_http_headers`, `auth`, `http_headers_helper`. CLI: `codex mcp add <name> --env K=V -- <cmd>`, `codex mcp add x --url ... --oauth-client-id ...`, `codex mcp list`. Docs give no GitHub snippet; derived config below is [U].

Codex GitHub review [C via search summary of developers.openai.com/codex/integrations/github]: comment `@codex review` on a PR or enable automatic reviews in Codex settings; Codex reads AGENTS.md for review rules (older docs: a `## Review guidelines` section in root AGENTS.md; newer docs: `## Code Review Rules`, nearest AGENTS.md; sources disagree, [U] which is current). GitHub flags only P0/P1 by default. The GitHub page itself 404'd on learn.chatgpt.com fetch; not verified directly.

---

## D. GitHub MCP server

Sources: https://github.com/github/github-mcp-server README and docs/server-configuration.md, https://code.claude.com/docs/en/mcp (fetched 2026-12-21).

Remote (hosted) server [V]: `https://api.githubcopilot.com/mcp/`; OAuth or PAT as `Authorization: Bearer <token>`. Insiders: `/mcp/insiders` or header `X-MCP-Insiders: true`.

Claude Code:
- Remote with PAT (docs example): `claude mcp add --transport http github https://api.githubcopilot.com/mcp/ --header "Authorization: Bearer YOUR_GITHUB_PAT"` [V]. Command does not validate the token; run `/mcp` to check.
- Local docker: `claude mcp add github -e GITHUB_PERSONAL_ACCESS_TOKEN=$GITHUB_PAT -- docker run -i --rm -e GITHUB_PERSONAL_ACCESS_TOKEN ghcr.io/github/github-mcp-server` [V]. Binary: `go build ./cmd/github-mcp-server`, run `github-mcp-server stdio`. Without a PAT the local server can use browser OAuth login (PAT wins if both set).
- Scopes: local (default, `~/.claude.json`, private), project (`.mcp.json` in repo root, shared via git, requires per-user approval prompt; `claude mcp reset-project-choices` resets), user (all projects). Precedence local > project > user, whole entry, no merge [V].
- Project `.mcp.json` with no secret committed [V format]:
```json
{
  "mcpServers": {
    "github": {
      "type": "http",
      "url": "https://api.githubcopilot.com/mcp/",
      "headers": {
        "Authorization": "Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}",
        "X-MCP-Toolsets": "context,repos,issues,pull_requests,actions",
        "X-MCP-Readonly": "true"
      }
    }
  }
}
```
  `${VAR}` and `${VAR:-default}` expand in command/args/env/url/headers. Unset var with no default: server loads with literal `${VAR}` and `claude mcp list` warns. `"type"` is required for URL entries (without it treated as stdio and fails). Each dev sets `GITHUB_PERSONAL_ACCESS_TOKEN` in their own shell/user env (never in repo). On Windows set via `setx` or a user env var, restart the terminal. Fine-grained PAT, repo-scoped, minimum scopes.
- Toolsets/read-only [V]: remote headers `X-MCP-Toolsets`, `X-MCP-Tools`, `X-MCP-Exclude-Tools`, `X-MCP-Readonly`, `X-MCP-Lockdown`, `X-MCP-Insiders`; path variants `/mcp/x/{toolset}`, `/readonly`, `/insiders`. Local flags/env: `--toolsets`/`GITHUB_TOOLSETS`, `--tools`/`GITHUB_TOOLS`, `--exclude-tools`, `--read-only`/`GITHUB_READ_ONLY`, `--lockdown-mode`/`GITHUB_LOCKDOWN_MODE`. Default toolsets: context, issues, pull_requests, repos, users. Read-only skips write tools even if requested by `--tools`.
- Suggested policy: committed `.mcp.json` read-only for everyone (issues, PRs, actions status); a dev who needs writes (create PR, comment) adds a local-scope override. Branch/PR creation can use `gh` CLI instead. [U opinion]

Codex (derived, [U] - docs give no GitHub snippet but format is from [V] MCP page): `.codex/config.toml` (trusted project) or `~/.codex/config.toml`:
```toml
[mcp_servers.github]
url = "https://api.githubcopilot.com/mcp/"
bearer_token_env_var = "GITHUB_PERSONAL_ACCESS_TOKEN"
http_headers = { "X-MCP-Toolsets" = "context,repos,issues,pull_requests,actions", "X-MCP-Readonly" = "true" }
```
Verify `codex mcp list` after adding.

---

## E. Small-team parallel AI development practices

Verified parts [V]: Claude worktrees (https://code.claude.com/docs/en/worktrees): `claude --worktree <name>` creates `.claude/worktrees/<name>/` on branch `worktree-<name>`, branching from the remote default branch by default (`worktree.baseRef: "head"` to branch from local HEAD); add `.claude/worktrees/` to .gitignore; `.worktreeinclude` (gitignore syntax) copies gitignored files such as `.env` into new worktrees; worktree is a fresh checkout so install deps there; `--worktree "#1234"` branches from a PR; subagents can run with `isolation: worktree`; worktrees share `.git`, project-scope plugins, and "don't ask again" permission rules saved to main checkout's settings.local.json (except on Windows); CLAUDE.md and rules load from the worktree; worktree creation refuses `.claude` symlinks; Git LFS `--local` filters give pointer files. Per-folder hook note: `${CLAUDE_PROJECT_DIR}` stays at launch dir; use hook input `cwd`. Merge queue (docs.github.com managing-a-merge-queue): workflows MUST include `merge_group:` trigger or required checks never report and merges fail; enabled via "Require merge queue" in branch protection/rulesets; cannot be set on wildcard branch patterns; plan availability not stated on the page [U].

Recommended workflow (synthesis; GitHub features below are [U] general knowledge unless noted):
1. Trunk-based with short-lived branches (hours to 1-2 days), PR into `main`, squash merge. Branch naming `<dev>/<phase2-lane>-<topic>` e.g. `dev-a/capture-m04-watcher`.
2. One worktree per active branch per dev (`git worktree add` or `claude --worktree`). One agent session per worktree. Never two agents in one worktree.
3. Lane ownership by path: each dev owns disjoint folders; a shared-files list (config, schema, router registration, lockfiles, migrations head) changes only via tiny "contract PRs" merged first.
4. Contract-first: before parallel build, merge interface stubs (Pydantic schemas, function signatures raising NotImplementedError, OpenAPI route stubs, TS types, DB migration revision reserved) so both lanes code against fixed contracts and tests with fakes.
5. Alembic: only one migration head. Rule: one dev owns each migration; the other rebases and re-points `down_revision`; CI step `alembic heads` must show exactly one head.
6. Lockfiles: dependency additions only by the owner of the manifest, in their own PR; others rebase; never hand-merge lockfiles, regenerate.
7. Branch protection on `main`: require PR, required status checks (backend, frontend, context-lint), require branches up to date (or merge queue), block force-push, linear history, dismiss stale approvals, require conversation resolution. 1 required review for 3 people, with the AI reviewer as advisory.
8. CODEOWNERS: map each lane's folders (incl. their CLAUDE.md/AGENTS.md) to the lane owner; shared/contract files to all or lead. Place at `.github/CODEOWNERS`.
9. PR template: summary, lane, files touched outside lane (must be empty or justified), tests run, memory docs updated (checkbox), contract changes (checkbox), student-data check.
10. Pre-commit (or `pre-commit` framework / husky): ruff, ruff format, tsc --noEmit on changed TS, secret scan (gitleaks), block `.env`/data files, context-file lint. Hooks can also be Claude Code hooks (PostToolUse format/lint) - but enforce again in CI since Codex users bypass Claude hooks.
11. AI PR review: Claude `anthropics/claude-code-action@v1` [V] (workflows below) and Codex cloud review `@codex review` [C]. Treat both as advisory; keep human approval required. Note [V]: pushes made with default `GITHUB_TOKEN` do not trigger CI; leave `github_token` unset so the action runs as the Claude GitHub App. Fork PRs get no secrets. Grant least permissions; use `--max-turns`, timeouts, concurrency groups for cost.

Claude Code Action workflows [V, from code.claude.com/docs/en/github-actions]:
- Setup: `/install-github-app` (github.com only) or manual: install Claude GitHub App, add secret `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`), copy `examples/claude.yml`. Admin rights needed. App permission set is broad (Contents, Issues, PRs, Actions r/w, ...) and cannot be subsetted; custom GitHub App is the alternative.
- Review workflow: trigger `pull_request` [opened, synchronize, ready_for_review, reopened]; `permissions: contents: read, pull-requests: read, issues: read, id-token: write`; steps `actions/checkout@v6` (fetch-depth 1) then `anthropics/claude-code-action@v1` with `plugin_marketplaces: https://github.com/anthropics/claude-plugins-official.git`, `plugins: code-review@claude-plugins-official`, `prompt: "/code-review:code-review --comment ${{ github.repository }}/pull/${{ github.event.pull_request.number }}"`, `claude_args: '--allowedTools "mcp__github_inline_comment__create_inline_comment"'`. Skips drafts/closed/trivial/already-commented PRs.
- Mention workflow: `issue_comment` + `pull_request_review_comment` [created], `if: contains(github.event.comment.body, '@claude')`, permissions contents/pull-requests/issues write, id-token write, actions read. Triggerer must have write access; bots rejected unless in `allowed_bots`.
- Repo CLAUDE.md is respected by the action; keep it concise because it is read each run.

Shared memory across devs (synthesis, [U] opinion, consistent with merge-conflict avoidance):
- Committed memory (git, reviewed) for facts everyone needs: decisions, architecture, module map, task board. Per-dev local memory (CLAUDE.local.md, `~/.claude`, Claude auto memory) for personal preferences and scratch; never the source of truth for the team.
- Avoid conflicts in shared markdown: (1) one file per entry (`docs/decisions/0007-title.md`, `docs/tasks/T-123.md`) instead of one big table; (2) append-only logs with per-developer files (`docs/sessions/<dev>/<date>.md`); (3) generated indexes (script builds INDEX.md from entry front matter, do not hand-edit); (4) single-writer rule per file (owner in CODEOWNERS); (5) `.gitattributes` `merge=union` for append-only logs (works for pure appends) [U - verify]; (6) a shared SESSION.md edited by two people is a conflict generator: make it per-dev.
- Auto memory is per repository and shared across worktrees of that repo on one machine [V]; it is NOT shared across people.

---

## F. CI for Python (FastAPI/pytest/Alembic) + React/Vite/TS (vitest/tsc)

Verified fragments [V]: `actions/setup-python@v5` with `cache: 'pip'` caches by requirements.txt/Pipfile.lock/poetry.lock; matrix over `python-version`; merge queue needs `merge_group`. (https://docs.github.com/en/actions/use-cases-and-examples/building-and-testing/building-and-testing-python.) Action major versions here are what the docs show today (`checkout@v6`, `setup-python@v5`); pin and check for newer. The rest is a recommended template [U].

```yaml
name: ci
on:
  pull_request:
  merge_group:
  push:
    branches: [main]
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true
permissions:
  contents: read
jobs:
  backend:
    runs-on: ubuntu-latest        # add windows-latest to matrix if prod parity with Windows matters
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
          cache-dependency-path: requirements*.txt   # adjust to real manifests
      - run: pip install -r requirements.txt -r requirements-dev.txt
      - run: ruff check . && ruff format --check .
      - name: Single Alembic head
        run: test "$(alembic heads | wc -l)" -eq 1
      - name: Migrations apply to empty DB
        run: alembic upgrade head      # sqlite or postgres service
      - run: pytest -q -m "not ml and not slow"
        env:
          KARMA_RUN_ML_TESTS: "0"
  frontend:
    runs-on: ubuntu-latest
    defaults: { run: { working-directory: frontend } }
    steps:
      - uses: actions/checkout@v6
      - uses: actions/setup-node@v4
        with:
          node-version: 22
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      - run: npm ci
      - run: npx tsc --noEmit
      - run: npm test -- --run
      - run: npm run build
  context-lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - run: python scripts/check_context_files.py   # to be written: every code folder has context file, size cap, valid @imports, no dangling paths
  ml-nightly:
    if: github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'
    # separate workflow/job; sets KARMA_RUN_ML_TESTS=1, downloads models, runs pytest -m ml
```
Gating heavy ML tests: mark with `@pytest.mark.ml`/`slow`, register markers in pytest.ini, and skip via `pytest.mark.skipif(os.environ.get("KARMA_RUN_ML_TESTS") != "1", ...)` or a conftest hook; run them in a separate scheduled/manual workflow (`workflow_dispatch`, `schedule`) with model caching via `actions/cache` keyed on model hash [U]. Never download models in the PR path. Required status checks = `backend`, `frontend`, `context-lint` job names (exact names matter for branch protection; with a matrix the check names include matrix values). Windows: dev machines are Windows; Linux CI is cheaper but can hide path-separator/CRLF bugs, so add a `windows-latest` backend job (even only smoke tests) and a `.gitattributes` with `* text=auto eol=lf` [U].

---

## Setup verification (2026-12-21)

The current official Codex docs were checked during repository setup. They confirm that Codex discovers one instruction file per directory from the project root through its startup directory, that project custom agents are standalone `.codex/agents/*.toml` files with `name`, `description` and `developer_instructions`, and that an HTTP MCP server can use `bearer_token_env_var`. This verifies the Codex agent and MCP syntax used by this setup. Sources: [AGENTS.md discovery](https://developers.openai.com/codex/guides/agents-md), [custom agent schema](https://developers.openai.com/codex/subagents), [MCP config](https://developers.openai.com/codex/mcp).

The repo's Codex agents explicitly instruct the model to open the folder AGENTS chain because automatic discovery stops at the startup directory. The `@AGENTS.md` bridge remains the team convention for Claude Code; it is not needed for Codex fallback discovery.

## Remaining caveats
- GitHub branch ruleset availability and required-check behavior must be confirmed against the live repo when configured.
- Model-backed accuracy and performance remain unmeasured until GT-1/GT-2 and local model runs are complete.
- GitHub branch protection / CODEOWNERS / rulesets / merge-queue plan availability and `merge=union` behavior: general knowledge, not fetched today.
- Community "folder-based architecture" articles were only skimmed through search snippets.

## Sources (all fetched 2026-12-21 unless noted)
- Claude Code memory: https://code.claude.com/docs/en/memory
- Claude Code subagents: https://code.claude.com/docs/en/sub-agents
- Claude Code large codebases: https://code.claude.com/docs/en/large-codebases
- Claude Code worktrees: https://code.claude.com/docs/en/worktrees
- Claude Code MCP: https://code.claude.com/docs/en/mcp
- Claude Code GitHub Actions: https://code.claude.com/docs/en/github-actions ; action repo https://github.com/anthropics/claude-code-action
- Codex AGENTS.md: https://learn.chatgpt.com/docs/agent-configuration/agents-md (from developers.openai.com/codex/guides/agents-md)
- Codex subagents: https://learn.chatgpt.com/docs/agent-configuration/subagents
- Codex MCP: https://learn.chatgpt.com/docs/extend/mcp?surface=cli
- Codex GitHub review (search summary only): https://developers.openai.com/codex/integrations/github
- GitHub MCP server: https://github.com/github/github-mcp-server ; https://github.com/github/github-mcp-server/blob/main/docs/server-configuration.md
- GitHub merge queue: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue
- GitHub Actions Python: https://docs.github.com/en/actions/use-cases-and-examples/building-and-testing/building-and-testing-python
- AGENTS.md ecosystem (search snippets, [C]): https://www.mintlify.com/agentsmd/agents.md/guides/monorepos ; https://flaviocopes.com/monorepo-guidance-for-agents/ ; https://dev.to/datadog-frontend-dev/steering-ai-agents-in-monorepos-with-agentsmd-13g0 ; https://www.augmentcode.com/guides/agents-md-vs-claude-md
