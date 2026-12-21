$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

uv run --frozen python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw 'backend pytest failed' }
uv run --frozen python -m pytest -q research/tests
if ($LASTEXITCODE -ne 0) { throw 'research tests failed' }
uv run --frozen python scripts/check_migrations.py
if ($LASTEXITCODE -ne 0) { throw 'migration check failed' }
Push-Location frontend
npm.cmd ci
if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
npm.cmd run typecheck
if ($LASTEXITCODE -ne 0) { throw 'frontend typecheck failed' }
npm.cmd test
if ($LASTEXITCODE -ne 0) { throw 'frontend tests failed' }
npm.cmd run build
if ($LASTEXITCODE -ne 0) { throw 'frontend build failed' }
Pop-Location
uv run --frozen python scripts/check_models.py
if ($LASTEXITCODE -ne 0) { throw 'model manifest check failed' }
uv run --frozen python scripts/check_context_files.py
if ($LASTEXITCODE -ne 0) { throw 'context check failed' }
uv run --frozen python scripts/check_codeowners.py
if ($LASTEXITCODE -ne 0) { throw 'CODEOWNERS check failed' }
uv run --frozen python scripts/check_forbidden_files.py
if ($LASTEXITCODE -ne 0) { throw 'forbidden-file check failed' }
uv run --frozen python scripts/build_decision_index.py --check
if ($LASTEXITCODE -ne 0) { throw 'decision index is stale; run scripts/build_decision_index.py' }
