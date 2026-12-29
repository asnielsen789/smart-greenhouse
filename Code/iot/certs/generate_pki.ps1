$ErrorActionPreference = "Stop"
$OPENSSL = "C:\Program Files\Git\usr\bin\openssl.exe"
$CERTS_DIR = $PSScriptRoot
$CA_DIR = "$CERTS_DIR\ca"
$GROUP_DIR = "$CERTS_DIR\group"
$BROKER_DIR = "$CERTS_DIR\broker"
$DEVICES_DIR = "$CERTS_DIR\devices"

Write-Host "=== Smart Greenhouse PKI Generator ===" -ForegroundColor Cyan

# --- Root CA ---
Write-Host "`n[1/3] Generating Root CA..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path $CA_DIR | Out-Null

& $OPENSSL req -x509 -newkey rsa:2048 -nodes `
    -keyout "$CA_DIR\ca.key" `
    -out "$CA_DIR\ca.crt" `
    -days 3650 `
    -subj "/C=DK/O=SmartGreenhouse/CN=Greenhouse Root CA"

if (-not $?) { throw "Failed to generate Root CA" }
Write-Host "  Root CA certificate: ca\ca.crt"
Write-Host "  Root CA key:         ca\ca.key"

# --- Group Certificate (shared claim cert for fleet provisioning) ---
Write-Host "`n[2/3] Generating Group Certificate..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path $GROUP_DIR | Out-Null

& $OPENSSL req -newkey rsa:2048 -nodes `
    -keyout "$GROUP_DIR\group.key" `
    -out "$GROUP_DIR\group.csr" `
    -subj "/C=DK/O=SmartGreenhouse/CN=Greenhouse Fleet Group"

& $OPENSSL x509 -req `
    -in "$GROUP_DIR\group.csr" `
    -CA "$CA_DIR\ca.crt" `
    -CAkey "$CA_DIR\ca.key" `
    -CAcreateserial `
    -out "$GROUP_DIR\group.crt" `
    -days 1825

if (-not $?) { throw "Failed to generate Group Certificate" }
Remove-Item "$GROUP_DIR\group.csr"
Write-Host "  Group certificate: group\group.crt"
Write-Host "  Group key:         group\group.key"

# --- Broker Certificate ---
Write-Host "`n[3/4] Generating Broker Certificate..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path $BROKER_DIR | Out-Null

& $OPENSSL req -newkey rsa:2048 -nodes `
    -keyout "$BROKER_DIR\broker.key" `
    -out "$BROKER_DIR\broker.csr" `
    -subj "/C=DK/O=SmartGreenhouse/CN=Greenhouse MQTT Broker"

& $OPENSSL x509 -req `
    -in "$BROKER_DIR\broker.csr" `
    -CA "$CA_DIR\ca.crt" `
    -CAkey "$CA_DIR\ca.key" `
    -CAcreateserial `
    -out "$BROKER_DIR\broker.crt" `
    -days 1825

if (-not $?) { throw "Failed to generate Broker Certificate" }
Remove-Item "$BROKER_DIR\broker.csr"
Write-Host "  Broker certificate: broker\broker.crt"
Write-Host "  Broker key:         broker\broker.key"

# --- Devices directory (certs generated at runtime by provisioning service) ---
Write-Host "`n[4/4] Preparing device certificate directory..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path $DEVICES_DIR | Out-Null
Write-Host "  Device certs will be generated in: devices\"

Write-Host "`n=== PKI generation complete ===" -ForegroundColor Green
Write-Host "Certificate hierarchy:"
Write-Host "  Root CA (ca\ca.crt)"
Write-Host "    +-- Broker cert (broker\broker.crt) - used by Mosquitto"
Write-Host "    +-- Group cert (group\group.crt) - baked into firmware"
Write-Host "    +-- Device certs (devices\<device-id>.crt) - issued at runtime"
