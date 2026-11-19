<#
.SYNOPSIS
    Starts the whole FYP stack (FastAPI backend + React/Vite frontend) from one
    terminal, waits until each is actually serving, and reports what happened.

.DESCRIPTION
    The backend is Python and the frontend is Node, so they are two separate
    processes - but this script launches, monitors and stops both from one place.

    It does NOT fake readiness: after starting each process it polls the real
    HTTP endpoint until it answers, and prints the result. If something fails to
    come up, the exact reason is shown and the other process is left running so
    you can read its log.

.PARAMETER BackendPort
    Port for the FastAPI backend. Default 8000.

.PARAMETER FrontendPort
    Port for the Vite dev server. Default 5173.

.PARAMETER SkipInstall
    Do not run pip/npm install before starting.

.EXAMPLE
    .\scripts\start-dev.ps1
    .\scripts\start-dev.ps1 -BackendPort 8012 -FrontendPort 5174
    .\scripts\start-dev.ps1 -SkipInstall

.NOTES
    Stop everything with:  .\scripts\stop-dev.ps1
    Logs are written to:   .dev-logs\backend.out.log  /  .dev-logs\frontend.out.log
#>

[CmdletBinding()]
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173,
    [switch]$SkipInstall
)

$ErrorActionPreference = 'Stop'

# --- paths -----------------------------------------------------------------
$RepoRoot    = Split-Path -Parent $PSScriptRoot
$BackendDir  = Join-Path $RepoRoot 'backend'
$FrontendDir = Join-Path $RepoRoot 'frontend'
$LogDir      = Join-Path $RepoRoot '.dev-logs'
$PidFile     = Join-Path $LogDir 'pids.json'

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Write-Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "    OK   $msg" -ForegroundColor Green }
function Write-Warn2($msg){ Write-Host "    WARN $msg" -ForegroundColor Yellow }
function Write-Bad($msg)  { Write-Host "    FAIL $msg" -ForegroundColor Red }

function Test-PortListening([int]$Port) {
    try {
        return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    } catch {
        return $false
    }
}

function Wait-Http([string]$Url, [int]$TimeoutSeconds = 45) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 4
            if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 400) { return $true }
        } catch { }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

# --- pre-flight ------------------------------------------------------------
Write-Step 'Pre-flight checks'

if (-not (Test-Path $BackendDir))  { Write-Bad "backend folder not found: $BackendDir";  exit 1 }
if (-not (Test-Path $FrontendDir)) { Write-Bad "frontend folder not found: $FrontendDir"; exit 1 }
Write-Ok 'project folders found'

if (Test-PortListening $BackendPort)  { Write-Bad "port $BackendPort is already in use (is the backend already running?)"; exit 1 }
if (Test-PortListening $FrontendPort) { Write-Bad "port $FrontendPort is already in use (is the frontend already running?)"; exit 1 }
Write-Ok "ports $BackendPort and $FrontendPort are free"

# The backend reads backend/.env; DATABASE_BACKEND=sqlite means the bundled
# local.db is used and nothing external is required. Just confirm it is there.
$envFile = Join-Path $BackendDir '.env'
if (Test-Path $envFile) {
    $backendCfg = (Get-Content $envFile -Raw)
    if ($backendCfg -match 'DATABASE_BACKEND\s*=\s*sqlite') {
        Write-Ok 'backend/.env -> DATABASE_BACKEND=sqlite (bundled local database)'
    } else {
        Write-Warn2 'backend/.env does not set DATABASE_BACKEND=sqlite; the app may try to reach Supabase'
    }
} else {
    Write-Warn2 'backend/.env not found - configuration may be missing'
}

# --- dependencies ----------------------------------------------------------
if (-not $SkipInstall) {
    Write-Step 'Dependencies'

    if (-not (Test-Path (Join-Path $FrontendDir 'node_modules'))) {
        Write-Host '    installing frontend packages (first run, may take a minute)...'
        Push-Location $FrontendDir
        try { & npm install 2>&1 | Out-Null; Write-Ok 'npm install done' }
        catch { Write-Bad "npm install failed: $_"; exit 1 }
        finally { Pop-Location }
    } else {
        Write-Ok 'frontend node_modules present (skipping npm install)'
    }

    # Only check that the backend can import its app; a missing package shows here.
    Push-Location $BackendDir
    try {
        & python -c "import uvicorn, fastapi" 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Host '    installing backend requirements...'
            & python -m pip install -r requirements.txt 2>&1 | Out-Null
        }
        Write-Ok 'backend dependencies importable'
    } catch {
        Write-Bad "backend dependency check failed: $_"
        exit 1
    } finally { Pop-Location }
} else {
    Write-Step 'Dependencies (skipped by -SkipInstall)'
}

# --- start backend ---------------------------------------------------------
Write-Step "Starting backend on port $BackendPort"
$backendOut = Join-Path $LogDir 'backend.out.log'
$backendErr = Join-Path $LogDir 'backend.err.log'

$backendProc = Start-Process -FilePath 'python' `
    -ArgumentList '-m', 'uvicorn', 'app.main:app', '--reload', '--port', "$BackendPort" `
    -WorkingDirectory $BackendDir `
    -RedirectStandardOutput $backendOut `
    -RedirectStandardError  $backendErr `
    -PassThru -WindowStyle Hidden

Write-Host "    pid $($backendProc.Id)  (log: .dev-logs\backend.err.log)"

if (Wait-Http "http://127.0.0.1:$BackendPort/health" 45) {
    Write-Ok "backend responding at http://127.0.0.1:$BackendPort"
} else {
    Write-Bad "backend did not answer on http://127.0.0.1:$BackendPort/health within 45s"
    Write-Host '    --- last lines of backend.err.log ---' -ForegroundColor DarkGray
    Get-Content $backendErr -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
    Write-Host '    Stopping backend. Fix the error above and re-run.' -ForegroundColor Yellow
    Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue
    exit 1
}

# Model readiness is a real signal, not an assumption.
try {
    $models = (Invoke-WebRequest -Uri "http://127.0.0.1:$BackendPort/health/models" -UseBasicParsing -TimeoutSec 8).Content | ConvertFrom-Json
    $loaded = $models.data.loaded
    $total  = $models.data.total
    if ($loaded -eq $total) { Write-Ok "AI models loaded: $loaded/$total" }
    else {
        Write-Warn2 "AI models loaded: $loaded/$total - some model artifacts are missing"
        foreach ($m in $models.data.models) {
            if (-not $m.loaded) { Write-Warn2 "  '$($m.key)' unavailable: $($m.error)" }
        }
    }
} catch {
    Write-Warn2 'could not read /health/models'
}

# --- start frontend --------------------------------------------------------
Write-Step "Starting frontend on port $FrontendPort"
$frontendOut = Join-Path $LogDir 'frontend.out.log'
$frontendErr = Join-Path $LogDir 'frontend.err.log'

# VITE_API_BASE_URL is read by Vite at start-up, so it must be set before launch
# and match the backend port actually in use.
$env:VITE_API_BASE_URL = "http://127.0.0.1:$BackendPort"
Write-Host "    VITE_API_BASE_URL=http://127.0.0.1:$BackendPort"

$frontendProc = Start-Process -FilePath 'cmd.exe' `
    -ArgumentList '/c', "npm run dev -- --port $FrontendPort" `
    -WorkingDirectory $FrontendDir `
    -RedirectStandardOutput $frontendOut `
    -RedirectStandardError  $frontendErr `
    -PassThru -WindowStyle Hidden

Write-Host "    pid $($frontendProc.Id)  (log: .dev-logs\frontend.out.log)"

if (Wait-Http "http://localhost:$FrontendPort" 60) {
    Write-Ok "frontend responding at http://localhost:$FrontendPort"
} else {
    Write-Bad "frontend did not answer on http://localhost:$FrontendPort within 60s"
    Write-Host '    --- last lines of frontend.out.log ---' -ForegroundColor DarkGray
    Get-Content $frontendOut -Tail 20 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
    Write-Host '    Backend is still running; stopping frontend only.' -ForegroundColor Yellow
    Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue
    exit 1
}

# --- record pids so stop-dev.ps1 can clean up ------------------------------
@{
    backend_pid    = $backendProc.Id
    frontend_pid   = $frontendProc.Id
    backend_port   = $BackendPort
    frontend_port  = $FrontendPort
    started_at     = (Get-Date).ToString('o')
} | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

# --- summary ---------------------------------------------------------------
Write-Host ''
Write-Host '  ------------------------------------------------' -ForegroundColor Green
Write-Host '   Stack is up' -ForegroundColor Green
Write-Host '  ------------------------------------------------' -ForegroundColor Green
Write-Host "   Frontend : http://localhost:$FrontendPort"
Write-Host "   Backend  : http://127.0.0.1:$BackendPort"
Write-Host "   API docs : http://127.0.0.1:$BackendPort/docs"
Write-Host "   Health   : http://127.0.0.1:$BackendPort/health"
Write-Host ''
Write-Host '   Demo logins (created by the seed script, if present):'
Write-Host '     demo.qa00@example.com  ...  demo.qa05@example.com'
Write-Host '     password: DemoPassword123'
Write-Host ''
Write-Host '   Logs     : .dev-logs\backend.*.log  and  .dev-logs\frontend.*.log'
Write-Host '   Stop     : .\scripts\stop-dev.ps1'
Write-Host '  ------------------------------------------------' -ForegroundColor Green
Write-Host ''

exit 0
