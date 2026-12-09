#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PY="${PYTHON_BIN:-python3}"
if [[ -x "backend/.venv/bin/python" ]]; then
  PY="backend/.venv/bin/python"
fi

echo "[1/6] Running ruff lint..."
(cd backend && "$ROOT_DIR/$PY" -m ruff check app tests training ../scripts ../lambda) || \
  (cd backend && ruff check app tests training ../scripts ../lambda)

echo "[2/6] Running quick pytest subset..."
(cd backend && "$PY" -m pytest -q tests/test_variable_validations.py tests/test_resource_policy_check.py tests/test_seed_safety.py tests/test_embedding_rate_limit.py || \
  pytest -q tests/test_variable_validations.py tests/test_resource_policy_check.py tests/test_seed_safety.py tests/test_embedding_rate_limit.py)

echo "[3/6] Checking Terraform formatting..."
terraform fmt -check -recursive infra/

echo "[4/6] Checking Terraform variable validations..."
"$PY" scripts/check_variable_validations.py

echo "[5/6] Auditing repository hygiene..."
"$PY" scripts/audit_repo.py

echo "[6/6] Checking serverless resource policy..."
"$PY" scripts/resource_policy_check.py --tf-dir infra/terraform
"$PY" scripts/resource_policy_check.py --tf-dir infra/bootstrap

echo "[Optional] Checking terraform validate..."
for tfdir in infra/bootstrap infra/terraform; do
  if (cd "$tfdir" && terraform init -backend=false -input=false >/dev/null 2>&1); then
    (cd "$tfdir" && terraform validate)
    if [[ "$tfdir" == "infra/terraform" ]]; then
      (cd "$tfdir" && TF_VAR_custom_domain="demo.example.com" \
        TF_VAR_acm_certificate_arn="arn:aws:acm:us-east-1:111111111111:certificate/00000000-0000-0000-0000-000000000000" \
        terraform validate)
    fi
    rm -rf "$tfdir/.terraform" "$tfdir/.terraform.lock.hcl"
  else
    echo "NOTE: Skipping local terraform validate in $tfdir (provider download blocked on this machine; CI runs terraform validate on ubuntu-latest)."
  fi
done

echo "PRE-PUSH CHECKS PASSED."
