# Start Rubrica locally on Windows (see docs/DEVELOPMENT.md).
#   powershell -ExecutionPolicy Bypass -File scripts\start_karma.ps1          # built site + API on :8000
#   powershell -ExecutionPolicy Bypass -File scripts\start_karma.ps1 -Dev     # API :8000 + Vite dev server :5173
#   powershell -ExecutionPolicy Bypass -File scripts\start_karma.ps1 -Api     # migrate, then API only (reload), foreground
# Python: -Python, else $env:KARMA_PYTHON, else <repo>\..\KARMA_ENV\Scripts\python.exe, else python on PATH.
# Data lives in KARMA_DATA_DIR (default <repo>\..\KARMA_DATA); see karma/paths.py.
param([switch]$Dev, [switch]$Api, [string]$Python = "")
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (-not $Python) {
    $venv = Join-Path (Split-Path -Parent $root) "KARMA_ENV\Scripts\python.exe"
    if ($env:KARMA_PYTHON) { $Python = $env:KARMA_PYTHON }
    elseif (Test-Path $venv) { $Python = $venv }
    else { $Python = "python" }
}
& $Python -m karma_web.migrate
if ($Api) {
    & $Python -m uvicorn karma_web.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir karma_web --reload-dir karma
} elseif ($Dev) {
    Start-Process -FilePath $Python -ArgumentList "-m uvicorn karma_web.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir karma_web --reload-dir karma" -WorkingDirectory $root
    Set-Location "$root\frontend"
    npm run dev
} else {
    if (-not (Test-Path "$root\frontend\dist\index.html")) {
        Push-Location "$root\frontend"; npm run build; Pop-Location
    }
    Write-Host "Rubrica running at http://127.0.0.1:8000  (Ctrl+C to stop)"
    & $Python -m uvicorn karma_web.main:app --host 127.0.0.1 --port 8000
}
