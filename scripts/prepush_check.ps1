$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Push-Location $RepoRoot
try {
    $Py = if (Test-Path "backend\.venv\Scripts\python.exe") { "backend\.venv\Scripts\python.exe" } else { "python" }

    Write-Host "[1/6] Running ruff lint..."
    Push-Location backend
    & (Join-Path $RepoRoot $Py) -m ruff check app tests training ..\scripts ..\lambda
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "[2/6] Running quick pytest subset..."
    & (Join-Path $RepoRoot $Py) -m pytest -q tests/test_variable_validations.py tests/test_resource_policy_check.py tests/test_seed_safety.py tests/test_embedding_rate_limit.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Pop-Location

    Write-Host "[3/6] Checking Terraform formatting..."
    terraform fmt -check -recursive infra/
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "[4/6] Checking Terraform variable validations..."
    & $Py scripts/check_variable_validations.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "[5/6] Auditing repository hygiene..."
    & $Py scripts/audit_repo.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "[6/6] Checking serverless resource policy..."
    & $Py scripts/resource_policy_check.py --tf-dir infra/terraform
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $Py scripts/resource_policy_check.py --tf-dir infra/bootstrap
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "[Optional] Checking terraform validate..."
    foreach ($dir in @("infra\bootstrap", "infra\terraform")) {
        Push-Location $dir
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        terraform init -backend=false -input=false *> $null
        $initRc = $LASTEXITCODE
        $ErrorActionPreference = $prevEap
        if ($initRc -eq 0) {
            terraform validate
            if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
            if ($dir -eq "infra\terraform") {
                $env:TF_VAR_custom_domain = "demo.example.com"
                $env:TF_VAR_acm_certificate_arn = "arn:aws:acm:us-east-1:111111111111:certificate/00000000-0000-0000-0000-000000000000"
                terraform validate
                $rc = $LASTEXITCODE
                Remove-Item Env:TF_VAR_custom_domain, Env:TF_VAR_acm_certificate_arn -ErrorAction SilentlyContinue
                if ($rc -ne 0) { Pop-Location; exit $rc }
            }
        } else {
            Write-Host "NOTE: Skipping local terraform validate in $dir (provider download blocked on this machine; CI runs terraform validate on ubuntu-latest)."
        }
        Remove-Item -Recurse -Force .terraform, .terraform.lock.hcl -ErrorAction SilentlyContinue
        Pop-Location
    }

    Write-Host "PRE-PUSH CHECKS PASSED."
} finally {
    Pop-Location
}
