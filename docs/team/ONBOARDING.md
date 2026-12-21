# KARMA onboarding

## 1. Install tools

- Install Python **3.12.x** and confirm `py -3.12 --version`.
- Install `uv` using the official Windows installer, then confirm `uv --version`.
- Install Node.js **24.16.0** (the repo pin is `.node-version`) and npm; confirm `node --version` and `npm --version`.
- Install the Windows CPU build of llama.cpp. Keep its executable and model outside the repository under your local data directory. Set `KARMA_LLAMA_CPP_DIR` to the directory containing the server executable.
- Install Git and GitHub CLI (`gh`); run `gh auth login`.

## 2. Install KARMA

```powershell
git clone https://github.com/drskittless/karma.git
cd karma
uv sync --frozen
Set-Location frontend
npm ci
Set-Location ..
```

## 3. Set up private data

1. Save the privately sent `KARMA_DATA_SHARE.zip` and matching `.sha256` file outside OneDrive.
2. In PowerShell, verify the downloaded archive against the supplied hash:

   ```powershell
   $expected = (Get-Content .\KARMA_DATA_SHARE.zip.sha256).Split()[0].ToLowerInvariant()
   $actual = (Get-FileHash .\KARMA_DATA_SHARE.zip -Algorithm SHA256).Hash.ToLowerInvariant()
   if ($actual -ne $expected) { throw 'KARMA data archive SHA-256 mismatch' }
   ```

3. Extract it to a local folder outside OneDrive, such as `D:\KARMA_DATA`.
4. Set `KARMA_DATA_DIR` to that folder in your user environment. Restart terminals and Codex/Claude after changing environment variables.
5. Run `uv run python scripts/check_models.py` to validate model files and manifests.

Never copy data, scans, ground-truth marks, model weights or local databases into the repo.

## 4. Configure GitHub access

Create a fine-grained GitHub personal access token scoped only to `drskittless/karma`, with the minimum repository permissions needed for your work: contents and pull requests read/write, issues read/write, and Actions read. Store it as the user environment variable `GITHUB_PERSONAL_ACCESS_TOKEN`; never put the token in a file or paste it into chat.

```powershell
[Environment]::SetEnvironmentVariable('GITHUB_PERSONAL_ACCESS_TOKEN', '<token>', 'User')
```

Restart tools so they inherit the variable. The repo MCP config uses this environment variable.

## 5. Claude Code setup

Install Claude Code using Anthropic's official instructions and authenticate with your account. Start it at the repo root. Read root `AGENTS.md`, your lane prompt and `docs/team/COLLABORATION.md`; then open each folder's `AGENTS.md` chain before reading or editing that folder. Use the named Claude agents in `.claude/agents/` and the model specified in each definition.

## 6. Codex setup

Install Codex using OpenAI's official instructions and authenticate. Open the repo as a trusted project so `.codex/config.toml` and `.codex/agents/` are available. Start at the repo root so Codex loads the root context file. Before touching a folder, explicitly open its `AGENTS.md` and every parent `AGENTS.md`; the root prompt repeats this instruction because Codex's automatic chain ends at the startup directory. Use custom agents when the installed Codex client supports them.

## 7. Check your environment

Run `scripts/check.ps1` on Windows or `scripts/check.sh` on Linux/macOS before opening a PR. It runs the same checks as CI. Model tests require the private models and must be reported separately.
