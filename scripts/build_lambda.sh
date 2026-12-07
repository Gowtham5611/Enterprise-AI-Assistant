#!/usr/bin/env bash
set -euo pipefail

# Build lean arm64 Lambda zip artifacts (<250 MB unpacked; zero torch/OCR/heavy deps).
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${ROOT_DIR}/infra/terraform/builds"
WORK_DIR="${ROOT_DIR}/.lambda_build"

rm -rf "$WORK_DIR"
mkdir -p "$OUT_DIR" "$WORK_DIR/layer/python" "$WORK_DIR/trigger" "$WORK_DIR/api" "$WORK_DIR/ingest" "$WORK_DIR/report"

echo "[build_lambda] 1/4 Building tiny ingest_trigger.zip"
cp "${ROOT_DIR}/lambda/ingest_trigger/handler.py" "$WORK_DIR/trigger/handler.py"
(cd "$WORK_DIR/trigger" && zip -q -r "${OUT_DIR}/ingest_trigger.zip" .)

echo "[build_lambda] 2/4 Installing lean arm64 dependencies into shared deps_layer.zip"
pip install \
  --quiet \
  --platform manylinux2014_aarch64 \
  --implementation cp \
  --python-version 3.11 \
  --only-binary=:all: \
  --target "$WORK_DIR/layer/python" \
  "fastapi>=0.115.0" \
  "mangum>=0.18.0" \
  "pydantic>=2.9.0" \
  "pydantic-settings>=2.5.0" \
  "email-validator>=2.2.0" \
  "sqlalchemy>=2.0.35" \
  "asyncpg>=0.29.0" \
  "qdrant-client>=1.12.0" \
  "argon2-cffi>=23.1.0" \
  "pyjwt>=2.9.0" \
  "python-multipart>=0.0.12" \
  "structlog>=24.4.0" \
  "prometheus-client>=0.21.0" \
  "httpx>=0.27.2" \
  "tenacity>=9.0.0" \
  "pypdf>=5.0.0" \
  "python-docx>=1.1.2" \
  "openpyxl>=3.1.5" \
  "reportlab>=4.2.5" \
  "langchain-core>=0.3.0" \
  "langgraph>=0.2.35" \
  "sqlglot>=25.0.0" \
  "networkx>=3.3" \
  "google-genai>=0.5.0"

# Strip caches/tests to minimize layer footprint well below 250 MB unzipped limit.
find "$WORK_DIR/layer/python" -type d -name "__pycache__" -prune -exec rm -rf {} +
find "$WORK_DIR/layer/python" -type d -name "*.dist-info" -prune -exec rm -rf {} +
(cd "$WORK_DIR/layer" && zip -q -r "${OUT_DIR}/deps_layer.zip" .)

echo "[build_lambda] 3/4 Building API Lambda zip"
cp -R "${ROOT_DIR}/backend/app" "$WORK_DIR/api/app"
find "$WORK_DIR/api" -type d -name "__pycache__" -prune -exec rm -rf {} +
(cd "$WORK_DIR/api" && zip -q -r "${OUT_DIR}/api.zip" .)

echo "[build_lambda] 4/4 Building ingest_worker.zip and report_worker.zip"
cp -R "${ROOT_DIR}/backend/app" "$WORK_DIR/ingest/app"
cp "${ROOT_DIR}/lambda/ingest_worker/handler.py" "$WORK_DIR/ingest/handler.py"
find "$WORK_DIR/ingest" -type d -name "__pycache__" -prune -exec rm -rf {} +
(cd "$WORK_DIR/ingest" && zip -q -r "${OUT_DIR}/ingest_worker.zip" .)

cp -R "${ROOT_DIR}/backend/app" "$WORK_DIR/report/app"
cp "${ROOT_DIR}/lambda/report_worker/handler.py" "$WORK_DIR/report/handler.py"
find "$WORK_DIR/report" -type d -name "__pycache__" -prune -exec rm -rf {} +
(cd "$WORK_DIR/report" && zip -q -r "${OUT_DIR}/report_worker.zip" .)

rm -rf "$WORK_DIR"
ls -lh "$OUT_DIR"
