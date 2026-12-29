$ROOT = (Resolve-Path "$PSScriptRoot\..").Path

Write-Host "Starting Mosquitto MQTT broker..." -ForegroundColor Cyan
Write-Host "  Config: broker\mosquitto.conf"
Write-Host "  TLS:    port 8883 (cert auth)"
Write-Host "  Plain:  port 1883 (localhost only, debug)"
Write-Host ""

New-Item -ItemType Directory -Force -Path "$ROOT\broker\data" | Out-Null

Push-Location $ROOT
try {
    & "C:\Program Files\mosquitto\mosquitto" -c "broker\mosquitto.conf" -v
} finally {
    Pop-Location
}
