<#
.SYNOPSIS
    Starts all Smart Greenhouse services in separate windows.
    Press any key in this window to gracefully shut everything down.

.DESCRIPTION
    Launch order:
      1. Mosquitto MQTT broker (TLS on 8883)
      2. AI API (FastAPI/uvicorn on 8000)
      3. Provisioning service
      4. Ingestion service
      5. Web dashboard (Flask on 5000)
      6. Simulated camera (optional, with -Camera flag)

.EXAMPLE
    .\start_all.ps1                    # Start all services except camera
    .\start_all.ps1 -Camera            # Also start the simulated camera
    .\start_all.ps1 -DbSetup          # Run database setup before starting
    .\start_all.ps1 -Camera -DbSetup  # First-time: db setup + all services + camera
#>

param(
    [switch]$Camera,
    [switch]$DbSetup
)

$ErrorActionPreference = "Stop"
$ROOT = Split-Path -Parent $MyInvocation.MyCommand.Path
$PID_FILE = Join-Path $ROOT ".service_pids"

# ── Preflight checks ────────────────────────────────────────────────

function Test-Prerequisite {
    param([string]$Name, [scriptblock]$Check, [string]$Fix)
    try { & $Check | Out-Null; return $true }
    catch {
        Write-Host "  MISSING: $Name" -ForegroundColor Red
        Write-Host "    Fix: $Fix" -ForegroundColor DarkGray
        return $false
    }
}

Write-Host "`nSmart Greenhouse - Service Launcher" -ForegroundColor Cyan
Write-Host ("=" * 45) -ForegroundColor DarkGray

Write-Host "`nChecking prerequisites..." -ForegroundColor Yellow
$ok = $true

if (-not (Test-Prerequisite "Mosquitto" { if (-not (Test-Path "C:\Program Files\mosquitto\mosquitto.exe")) { throw } } "Install Mosquitto from mosquitto.org")) { $ok = $false }
if (-not (Test-Prerequisite "Python" { python --version } "Install Python 3.10+")) { $ok = $false }
if (-not (Test-Prerequisite "PostgreSQL" { $tcp = New-Object System.Net.Sockets.TcpClient; $tcp.Connect("localhost", 5432); $tcp.Close() } "Start PostgreSQL service")) { $ok = $false }
if (-not (Test-Prerequisite "paho-mqtt" { python -c "import paho.mqtt" } "Run: pip install -r requirements.txt")) { $ok = $false }
if (-not (Test-Prerequisite "torch" { python -c "import torch" } "Run: pip install -r requirements.txt")) { $ok = $false }

if (-not $ok) {
    Write-Host "`nPrerequisite check failed. Fix the above issues and retry." -ForegroundColor Red
    exit 1
}
Write-Host "  All prerequisites OK" -ForegroundColor Green

# ── Database setup ──────────────────────────────────────────────────

if ($DbSetup) {
    Write-Host "`nRunning database setup..." -ForegroundColor Yellow
    Push-Location $ROOT
    try { python iot/services/db_setup.py 2>&1 | ForEach-Object { Write-Host "  $_" -ForegroundColor DarkGray } }
    catch { Write-Host "  Database setup failed (may already exist)" -ForegroundColor DarkYellow }
    finally { Pop-Location }
}

# ── Service launcher ────────────────────────────────────────────────

$processes = @()

function Start-Service {
    param(
        [string]$Name,
        [string]$Command,
        [string]$WorkDir,
        [string]$WindowTitle
    )

    $proc = Start-Process powershell -ArgumentList @(
        "-NoExit", "-Command",
        "`$Host.UI.RawUI.WindowTitle = '$WindowTitle'; Set-Location '$WorkDir'; $Command"
    ) -PassThru

    $script:processes += @{ Name = $Name; Pid = $proc.Id }
    Write-Host "  Started $Name (PID $($proc.Id))" -ForegroundColor Green
    Start-Sleep -Milliseconds 500
}

Write-Host "`nStarting services..." -ForegroundColor Yellow

# 1. Mosquitto broker (must run from iot/ so relative paths in config work)
$iotDir = Join-Path $ROOT "iot"
New-Item -ItemType Directory -Force -Path (Join-Path $iotDir "broker\data") | Out-Null
Start-Service "Mosquitto Broker" `
    "& 'C:\Program Files\mosquitto\mosquitto' -c 'broker\mosquitto.conf' -v" `
    $iotDir `
    "SG: Mosquitto Broker (8883)"

# Wait for broker (use plaintext port 1884 to avoid TLS handshake errors in logs)
Write-Host "  Waiting for broker..." -ForegroundColor DarkGray -NoNewline
$brokerReady = $false
for ($i = 0; $i -lt 10; $i++) {
    Start-Sleep -Seconds 1
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $tcp.Connect("localhost", 1884)
        $tcp.Close()
        $brokerReady = $true
        break
    } catch {}
    Write-Host "." -NoNewline -ForegroundColor DarkGray
}
if ($brokerReady) { Write-Host " ready" -ForegroundColor Green }
else { Write-Host " timeout (continuing anyway)" -ForegroundColor DarkYellow }

# 2. AI API
Start-Service "AI API" `
    "python -m uvicorn ai.api:app --port 8000 --host 0.0.0.0" `
    $ROOT `
    "SG: AI API (8000)"

# Wait for AI API (TCP check — model loading can take a few seconds)
Write-Host "  Waiting for AI API..." -ForegroundColor DarkGray -NoNewline
$apiReady = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Seconds 1
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $tcp.Connect("localhost", 8000)
        $tcp.Close()
        $apiReady = $true
        break
    } catch {}
    Write-Host "." -NoNewline -ForegroundColor DarkGray
}
if ($apiReady) { Write-Host " ready" -ForegroundColor Green }
else { Write-Host " timeout (continuing anyway)" -ForegroundColor DarkYellow }

# 3. Provisioning service
Start-Service "Provisioning" `
    "python iot/services/provisioning_service.py" `
    $ROOT `
    "SG: Provisioning Service"

# 4. Ingestion service
Start-Service "Ingestion" `
    "python iot/services/ingestion_service.py" `
    $ROOT `
    "SG: Ingestion Service"

# 5. Web dashboard
Start-Service "Dashboard" `
    "python web/web_dashboard.py" `
    $ROOT `
    "SG: Dashboard (5000)"

# 6. Simulated camera (optional)
if ($Camera) {
    Start-Sleep -Seconds 2
    Start-Service "Sim Camera" `
        "python iot/sim/sim_camera.py" `
        $ROOT `
        "SG: Simulated Camera"
}

# ── Save PIDs for stop script ───────────────────────────────────────

$processes | ForEach-Object { "$($_.Pid)|$($_.Name)" } | Set-Content $PID_FILE -Encoding utf8

# ── Summary ─────────────────────────────────────────────────────────

Write-Host "`n$("=" * 45)" -ForegroundColor DarkGray
Write-Host "All services running!" -ForegroundColor Green
Write-Host ""
Write-Host "  Dashboard:    http://localhost:5000" -ForegroundColor Cyan
Write-Host "  AI API:       http://localhost:8000/api/health" -ForegroundColor Cyan
Write-Host "  MQTT Broker:  localhost:8883 (TLS)" -ForegroundColor Cyan
Write-Host ""
if (-not $Camera) {
    Write-Host "  Start a simulated camera separately:" -ForegroundColor DarkGray
    Write-Host "    python iot/sim/sim_camera.py" -ForegroundColor DarkGray
    Write-Host ""
}
Write-Host "Press any key to stop all services..." -ForegroundColor Yellow
Write-Host "$("=" * 45)" -ForegroundColor DarkGray

$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")

# ── Shutdown ────────────────────────────────────────────────────────

Write-Host "`nShutting down services..." -ForegroundColor Yellow

# Stop in reverse order
[array]::Reverse($processes)
foreach ($svc in $processes) {
    try {
        $proc = Get-Process -Id $svc.Pid -ErrorAction Stop
        Stop-Process -Id $svc.Pid -ErrorAction Stop
        Write-Host "  Stopped $($svc.Name) (PID $($svc.Pid))" -ForegroundColor Green
    } catch {
        Write-Host "  $($svc.Name) already stopped" -ForegroundColor DarkGray
    }
}

# Clean up child processes (uvicorn spawns workers, flask reloader, etc.)
$childNames = @("mosquitto", "python", "uvicorn")
# Only kill orphaned children from our service windows — check window title
# This is best-effort; the Stop-Process above handles the main processes

Remove-Item $PID_FILE -Force -ErrorAction SilentlyContinue

Write-Host "`nAll services stopped." -ForegroundColor Green
