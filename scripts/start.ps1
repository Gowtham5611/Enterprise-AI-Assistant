# One-command startup for Windows (Docker Compose if available, else DEV MODE)
$ErrorActionPreference = "SilentlyContinue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "Stopping any stale processes on ports 8000 and 3000..."
foreach ($port in @(8000, 3000)) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        if ($c.OwningProcess -and $c.OwningProcess -ne 0) {
            Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue
        }
    }
}

$dockerOk = $false
try {
    docker info *> $null
    if ($LASTEXITCODE -eq 0) { $dockerOk = $true }
} catch {}

if ($dockerOk) {
    Write-Host "Docker daemon detected. Starting full stack via docker compose..."
    docker compose up --build -d
} else {
    Write-Host "Docker unavailable -> starting DEV MODE (SQLite + local Qdrant + in-process worker)..."
    Start-Process -FilePath "$Root\backend\.venv\Scripts\python.exe" -ArgumentList "-u", "scripts\run_local_backend.py" -WorkingDirectory $Root -WindowStyle Hidden
    if (Test-Path "$Root\frontend\.next\standalone\server.js") {
        $env:PORT = "3000"
        Start-Process -FilePath "node" -ArgumentList ".next\standalone\server.js" -WorkingDirectory "$Root\frontend" -WindowStyle Hidden
    } else {
        Start-Process -FilePath "npx.cmd" -ArgumentList "next", "start", "-p", "3000" -WorkingDirectory "$Root\frontend" -WindowStyle Hidden
    }
}

Write-Host "Waiting for backend readiness..."
for ($i = 0; $i -lt 45; $i++) {
    try {
        $h = Invoke-RestMethod "http://127.0.0.1:8000/api/v1/health/deep" -TimeoutSec 3
        if ($h) {
            Write-Host "Backend ready (status=$($h.status), dev_mode=$($h.dev_mode))"
            break
        }
    } catch {}
    Start-Sleep -Seconds 2
}

for ($i = 0; $i -lt 15; $i++) {
    try {
        $fe = Invoke-WebRequest "http://localhost:3000" -UseBasicParsing -TimeoutSec 3
        if ($fe.StatusCode -eq 200) {
            Write-Host "Frontend ready (HTTP 200)"
            break
        }
    } catch {}
    Start-Sleep -Seconds 1
}

Write-Host ""
Write-Host "App URLs:"
Write-Host "  Frontend: http://localhost:3000"
Write-Host "  Backend:  http://127.0.0.1:8000/docs"
Write-Host "  Health:   http://127.0.0.1:8000/api/v1/health/deep"
