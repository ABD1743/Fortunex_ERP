<#
.SYNOPSIS
  Start the Fortunex ERP local demo on this PC (no Azure, no Docker).
.DESCRIPTION
  Checks what the demo needs, prepares its database and starts the API, the document and AI
  workers and the web app. Stop with Ctrl+C. See docs/modules/local-demo.md.
.PARAMETER Reset
  Delete the demo's earlier data and documents first (the demo database only).
.PARAMETER PrepareOnly
  Prepare the database and stop.
#>
param([switch]$Reset, [switch]$PrepareOnly)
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
    Write-Host 'The local demo needs:' -ForegroundColor Yellow
    $missing | ForEach-Object { Write-Host "  - $_" }
    exit 1
}

$settings = @('--settings', 'config.settings.localdemo')
Push-Location $backend
try {
    $prepare = @('manage.py', 'prepare_local_demo') + $settings
    if ($Reset) { $prepare += '--reset' }
    & $python @prepare
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if (-not $PrepareOnly) {
        & $python -u manage.py run_local_demo @settings
        exit $LASTEXITCODE
    }
}
finally {
    Pop-Location
}
