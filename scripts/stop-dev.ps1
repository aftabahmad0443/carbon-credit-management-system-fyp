<#
.SYNOPSIS
    Stops the backend and frontend started by start-dev.ps1.

.DESCRIPTION
    Reads the pids recorded by start-dev.ps1 and stops exactly those processes,
    then clears anything still listening on the two ports (which catches child
    processes such as the Vite node server or the uvicorn reloader worker).

.EXAMPLE
    .\scripts\stop-dev.ps1
    .\scripts\stop-dev.ps1 -BackendPort 8012 -FrontendPort 5174
#>

[CmdletBinding()]
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = 'Continue'

$RepoRoot = Split-Path -Parent $PSScriptRoot
$LogDir   = Join-Path $RepoRoot '.dev-logs'
$PidFile  = Join-Path $LogDir 'pids.json'

function Stop-Tree([int]$ProcessId, [string]$Label) {
    # uvicorn --reload and `vite` both spawn child processes (a reloader worker /
    # a node server). Killing only the recorded pid leaves the child listening on
    # the port, so the whole tree is stopped. taskkill /T is the reliable way to
    # do that on Windows; the plain Stop-Process call is a fallback.
    if (-not $ProcessId) { return $false }
    $exists = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $exists) {
        Write-Host "    $Label pid $ProcessId already gone"
        return $false
    }
    & taskkill /PID $ProcessId /T /F 2>&1 | Out-Null
    Write-Host "    $Label stopped pid $ProcessId (and its children)" -ForegroundColor Green
    return $true
}

function Stop-ByPort([int]$Port, [string]$Label) {
    # Prefer netstat: it reports the pid that genuinely holds the socket. When a
    # uvicorn --reload supervisor has already exited, Get-NetTCPConnection can
    # still name the dead supervisor while a worker keeps the port open, so we
    # take the owner from both sources and kill every candidate.
    $owners = @()

    $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if ($conns) { $owners += ($conns | Select-Object -ExpandProperty OwningProcess -Unique) }

    $lines = netstat -ano 2>$null | Select-String ":$Port\s" | Select-String 'LISTENING'
    foreach ($line in $lines) {
        $parts = ($line.ToString().Trim() -split '\s+')
        if ($parts.Length -ge 5 -and $parts[-1] -match '^\d+$') { $owners += [int]$parts[-1] }
    }

    $owners = $owners | Where-Object { $_ } | Select-Object -Unique
    if (-not $owners) {
        Write-Host "    $Label (port $Port): nothing listening"
        return
    }
    $killed = @()
    foreach ($owner in $owners) {
        & taskkill /PID $owner /T /F 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) { $killed += $owner }
    }
    if ($killed.Count) { Write-Host "    $Label (port $Port): stopped pid(s) $($killed -join ', ')" -ForegroundColor Green }
    else { Write-Host "    $Label (port $Port): still held by $($owners -join ', ') - close it manually" -ForegroundColor Yellow }
}

function Stop-ProjectProcesses([string]$Label, [int[]]$ExcludePids) {
    # Last resort for a uvicorn --reload worker. The reloader runs the worker via
    # multiprocessing.spawn, so the survivor's command line looks like:
    #   python -c "...spawn_main(parent_pid=22760, pipe_handle=...)" --multiprocessing-fork
    # It contains neither "uvicorn" nor the app path, and its executable lives in
    # the Python install, not the repo - so name/path matching alone misses it.
    # The reliable signal is: a multiprocessing spawn whose parent no longer
    # exists (an orphaned reloader worker).
    $candidates = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue
    $stopped = @()
    foreach ($p in $candidates) {
        if ($ExcludePids -contains [int]$p.ProcessId) { continue }
        if ([int]$p.ProcessId -eq $PID) { continue }

        $cmd = "$($p.CommandLine)"
        $isSpawn = $cmd -match 'spawn_main|multiprocessing' -or $cmd -match 'uvicorn|app\.main:app'
        if (-not $isSpawn) { continue }

        # An orphaned worker has a parent pid that is not running any more.
        $parentAlive = Get-Process -Id $p.ParentProcessId -ErrorAction SilentlyContinue
        $orphaned = -not $parentAlive

        if ($isSpawn -and $orphaned) {
            & taskkill /PID $p.ProcessId /T /F 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) { $stopped += $p.ProcessId }
        }
    }
    if ($stopped.Count) {
        Write-Host "    ${Label}: stopped orphaned backend worker(s) $($stopped -join ', ')" -ForegroundColor Green
    }
}

Write-Host "`n==> Stopping the dev stack" -ForegroundColor Cyan

if (Test-Path $PidFile) {
    try {
        $pids = Get-Content $PidFile -Raw | ConvertFrom-Json
        Stop-Tree $pids.backend_pid  'backend '  | Out-Null
        Stop-Tree $pids.frontend_pid 'frontend'  | Out-Null
        if ($pids.backend_port)  { $BackendPort  = $pids.backend_port }
        if ($pids.frontend_port) { $FrontendPort = $pids.frontend_port }
    } catch {
        Write-Host "    could not read pids.json: $_" -ForegroundColor Yellow
    }
} else {
    Write-Host '    pids.json not found; falling back to port lookup'
}

# Always sweep the ports too: this is what actually guarantees the reloader
# worker and the vite node server are gone.
Stop-ByPort $BackendPort  'backend '
Stop-ByPort $FrontendPort 'frontend'

# Last resort for an orphaned worker whose parent died and whose socket is
# attributed to the dead parent.
Stop-ProjectProcesses 'sweep' @($BackendPort, $FrontendPort)

Remove-Item $PidFile -Force -ErrorAction SilentlyContinue

Write-Host "`n  Stack stopped.`n" -ForegroundColor Green
exit 0
