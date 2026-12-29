<#
.SYNOPSIS
    Stops all Smart Greenhouse services.
    Use this if you closed the start_all.ps1 window without pressing a key.
#>

$ROOT = Split-Path -Parent $MyInvocation.MyCommand.Path
$PID_FILE = Join-Path $ROOT ".service_pids"

Write-Host "`nSmart Greenhouse - Service Shutdown" -ForegroundColor Cyan
Write-Host ("=" * 45) -ForegroundColor DarkGray

$stopped = 0

# Method 1: Use saved PID file
if (Test-Path $PID_FILE) {
    Write-Host "`nStopping tracked services..." -ForegroundColor Yellow
    $lines = Get-Content $PID_FILE
    [array]::Reverse($lines)
    foreach ($line in $lines) {
        $parts = $line.Split("|")
        $pid = [int]$parts[0]
        $name = $parts[1]
        try {
            Stop-Process -Id $pid -Force -ErrorAction Stop
            Write-Host "  Stopped $name (PID $pid)" -ForegroundColor Green
            $stopped++
        } catch {
            Write-Host "  $name (PID $pid) already stopped" -ForegroundColor DarkGray
        }
    }
    Remove-Item $PID_FILE -Force
}

# Method 2: Find by window title (fallback if PID file is gone)
Write-Host "`nScanning for service windows..." -ForegroundColor Yellow
$sgProcesses = Get-Process powershell -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowTitle -like "SG: *" }

foreach ($proc in $sgProcesses) {
    try {
        Write-Host "  Stopping '$($proc.MainWindowTitle)' (PID $($proc.Id))" -ForegroundColor Green
        Stop-Process -Id $proc.Id -Force
        $stopped++
    } catch {}
}

# Method 3: Check for orphaned mosquitto processes we started
$mosquittoProcs = Get-Process mosquitto -ErrorAction SilentlyContinue
foreach ($proc in $mosquittoProcs) {
    try {
        Stop-Process -Id $proc.Id -Force
        Write-Host "  Stopped orphaned mosquitto (PID $($proc.Id))" -ForegroundColor Green
        $stopped++
    } catch {}
}

if ($stopped -eq 0) {
    Write-Host "  No running services found." -ForegroundColor DarkGray
}

Write-Host "`nDone." -ForegroundColor Green
