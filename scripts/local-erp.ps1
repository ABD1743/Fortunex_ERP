<#
.SYNOPSIS
  Start the real Fortunex ERP on this PC: real people, each with their own login.
.DESCRIPTION
  Separate from the demo: the database named in backend\.env, sign-in with employee ID and password.
  Brings the database up to date and starts the API, the workers and the web app. Stop with Ctrl+C.
  Only this PC reaches it. See docs/modules/people-and-sign-in.md.
.PARAMETER PrepareOnly
  Bring the database up to date and stop.
#>
param([switch]$PrepareOnly)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$web = Join-Path $root 'frontend\web'
$python = Join-Path $backend '.venv\Scripts\python.exe'

$missing = @()
if (-not (Test-Path $python)) {
    $missing += 'Python packages: cd backend; python -m venv .venv; .venv\Scripts\python -m pip install -r requirements-dev.txt'
}
if (-not (Test-Path (Join-Path $backend '.env'))) {
    $missing += 'Settings: copy backend\.env.example to backend\.env and enter the PostgreSQL login'
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { $missing += 'Node.js 22 or newer' }
if (-not (Test-Path (Join-Path $web 'node_modules\vite\bin\vite.js'))) { $missing += 'Web packages: cd frontend\web; npm ci' }
$postgres = @(Get-Service -Name 'postgresql*' -ErrorAction SilentlyContinue)
if ($postgres.Count -gt 0 -and -not ($postgres | Where-Object { $_.Status -eq 'Running' })) {
    $missing += "PostgreSQL is stopped: start the service '$($postgres[0].Name)'"
}
if ($missing.Count -gt 0) {
    Write-Host 'Fortunex ERP needs:' -ForegroundColor Yellow
    $missing | ForEach-Object { Write-Host "  - $_" }
    exit 1
}

$settings = @('--settings', 'config.settings.localerp')
Push-Location $backend
try {
    $prepare = @('manage.py', 'prepare_local_erp') + $settings
    & $python @prepare
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if (-not $PrepareOnly) {
        & $python -u manage.py run_local_erp @settings
        exit $LASTEXITCODE
    }
}
finally {
    Pop-Location
}
