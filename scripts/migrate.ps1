<#!
.SYNOPSIS
Run Alembic database migrations against Postgres (local or Neon via AWS SSM).
#>
param(
    [string]$SsmParamName = "/enterprise-rag/prod/database_url",
    [string]$Region = "ap-south-1"
)

$ErrorActionPreference = "Stop"

if (-not $env:DATABASE_URL) {
    Write-Host "DATABASE_URL not set; fetching $SsmParamName from SSM ($Region)..."
    $val = aws ssm get-parameter --name $SsmParamName --with-decryption --region $Region --query "Parameter.Value" --output text
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($val)) {
        throw "Failed to resolve DATABASE_URL from env or SSM parameter $SsmParamName"
    }
    $env:DATABASE_URL = $val.Trim()
}

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BackendDir = Join-Path $RepoRoot "backend"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    $PythonExe = "python"
}

Push-Location $BackendDir
try {
    & $PythonExe -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        throw "Alembic migration failed with exit code $LASTEXITCODE"
    }
    Write-Host "Alembic migrations applied cleanly."
}
finally {
    Pop-Location
}
