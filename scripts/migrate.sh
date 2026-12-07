#!/usr/bin/env bash
set -euo pipefail

SSM_PARAM_NAME="${1:-/enterprise-rag/prod/database_url}"
AWS_REGION="${AWS_REGION:-ap-south-1}"

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "DATABASE_URL not set; fetching ${SSM_PARAM_NAME} from SSM (${AWS_REGION})..."
  DATABASE_URL="$(aws ssm get-parameter \
    --name "${SSM_PARAM_NAME}" \
    --with-decryption \
    --region "${AWS_REGION}" \
    --query "Parameter.Value" \
    --output text)"
  export DATABASE_URL
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${REPO_ROOT}/backend"
python -m alembic upgrade head
echo "Alembic migrations applied cleanly."
