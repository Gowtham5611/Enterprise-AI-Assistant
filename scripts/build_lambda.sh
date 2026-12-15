#!/usr/bin/env bash
set -euo pipefail

# Build lean arm64 Lambda zip artifacts and enforce AWS size limits.
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${ROOT_DIR}/infra/terraform/builds"
WORK_DIR="${ROOT_DIR}/.lambda_build"

rm -rf "$WORK_DIR"
mkdir -p "$OUT_DIR" "$WORK_DIR/layer/python" "$WORK_DIR/media_layer/python" "$WORK_DIR/agent_layer/python" "$WORK_DIR/trigger" "$WORK_DIR/api" "$WORK_DIR/ingest" "$WORK_DIR/report"

prune_tree() {
  local target="$1"
  find "$target" -type d \( -name "__pycache__" -o -name "tests" -o -name "test" -o -name "testing" -o -name "examples" -o -name "benchmarks" -o -name "doc" -o -name "docs" \) -prune -exec rm -rf {} +
  find "$target" -type f \( -name "*.pyc" -o -name "*.pyo" -o -name "*.pyi" -o -name "*.a" \) -delete
  rm -rf "$target/sqlalchemy/dialects/mysql" "$target/sqlalchemy/dialects/mssql" "$target/sqlalchemy/dialects/oracle" "$target/sqlalchemy/ext/mypy" "$target/lxml/isoschematron" 2>/dev/null || true
}

echo "[build_lambda] 1/6 Building ingest_trigger.zip"
cp "${ROOT_DIR}/lambda/ingest_trigger/handler.py" "$WORK_DIR/trigger/handler.py"
(cd "$WORK_DIR/trigger" && zip -q -r "${OUT_DIR}/ingest_trigger.zip" .)

echo "[build_lambda] 2/6 Installing shared arm64 wheels into deps_layer.zip"
pip install \
  --quiet \
  --platform manylinux_2_17_aarch64 \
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
  "sqlalchemy[asyncio]>=2.0.35" \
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
  "pillow>=10.4.0" \
  "sqlglot>=25.0.0" \
  "networkx>=3.3" \
  "google-genai>=0.5.0"

prune_tree "$WORK_DIR/layer/python"
(cd "$WORK_DIR/layer" && zip -q -r "${OUT_DIR}/deps_layer.zip" .)

echo "[build_lambda] 3/6 Installing arm64 multimodal media wheels into media_layer.zip"
pip install \
  --quiet \
  --no-deps \
  --platform manylinux_2_26_aarch64 \
  --platform manylinux_2_17_aarch64 \
  --platform manylinux2014_aarch64 \
  --implementation cp \
  --python-version 3.11 \
  --only-binary=:all: \
  --target "$WORK_DIR/media_layer/python" \
  "pymupdf>=1.24.10,<1.26.1" \
  "zxing-cpp>=2.2.0"

prune_tree "$WORK_DIR/media_layer/python"
(cd "$WORK_DIR/media_layer" && zip -q -r "${OUT_DIR}/media_layer.zip" .)

echo "[build_lambda] 4/6 Installing arm64 LangGraph wheels into agent_layer.zip"
pip install \
  --quiet \
  --platform manylinux_2_17_aarch64 \
  --platform manylinux2014_aarch64 \
  --implementation cp \
  --python-version 3.11 \
  --only-binary=:all: \
  --target "$WORK_DIR/agent_layer/python" \
  "langchain-core>=0.3.0" \
  "langgraph>=0.2.35"

prune_tree "$WORK_DIR/agent_layer/python"
(cd "$WORK_DIR/agent_layer" && zip -q -r "${OUT_DIR}/agent_layer.zip" .)

echo "[build_lambda] 5/6 Building API Lambda zip"
cp -R "${ROOT_DIR}/backend/app" "$WORK_DIR/api/app"
find "$WORK_DIR/api" -type d -name "__pycache__" -prune -exec rm -rf {} +
(cd "$WORK_DIR/api" && zip -q -r "${OUT_DIR}/api.zip" .)

echo "[build_lambda] 6/6 Building ingest_worker.zip and report_worker.zip"
cp -R "${ROOT_DIR}/backend/app" "$WORK_DIR/ingest/app"
cp "${ROOT_DIR}/lambda/ingest_worker/handler.py" "$WORK_DIR/ingest/handler.py"
find "$WORK_DIR/ingest" -type d -name "__pycache__" -prune -exec rm -rf {} +
(cd "$WORK_DIR/ingest" && zip -q -r "${OUT_DIR}/ingest_worker.zip" .)

cp -R "${ROOT_DIR}/backend/app" "$WORK_DIR/report/app"
cp "${ROOT_DIR}/lambda/report_worker/handler.py" "$WORK_DIR/report/handler.py"
find "$WORK_DIR/report" -type d -name "__pycache__" -prune -exec rm -rf {} +
(cd "$WORK_DIR/report" && zip -q -r "${OUT_DIR}/report_worker.zip" .)

echo "[build_lambda] Checking zipped and unzipped AWS Lambda size limits..."
python - "$OUT_DIR" "$WORK_DIR" <<'PY'
import pathlib, sys, zipfile

out_dir = pathlib.Path(sys.argv[1])
MAX_ZIP_S3 = 69 * 1024 * 1024       # AWS S3 zip upload ceiling (~70 MB)
MAX_DIRECT_ZIP = 50 * 1024 * 1024   # AWS direct filename upload ceiling (50 MB)
MAX_UNZIPPED = 250 * 1024 * 1024    # AWS function + all layers unpacked ceiling (250 MB)

sizes = {}
for name in ["deps_layer.zip", "media_layer.zip", "agent_layer.zip", "api.zip", "ingest_trigger.zip", "ingest_worker.zip", "report_worker.zip"]:
    p = out_dir / name
    z_bytes = p.stat().st_size
    with zipfile.ZipFile(p) as zf:
        u_bytes = sum(i.file_size for i in zf.infolist())
    sizes[name] = (z_bytes, u_bytes)
    print(f"  {name:20s}: zip={z_bytes / (1024*1024):6.2f} MB  unzipped={u_bytes / (1024*1024):6.2f} MB")
    if z_bytes > MAX_ZIP_S3:
        raise SystemExit(f"ERROR: {name} zipped size exceeds AWS 70 MB S3 limit ({z_bytes} bytes)")

deps_u = sizes["deps_layer.zip"][1]
media_u = sizes["media_layer.zip"][1]
agent_u = sizes["agent_layer.zip"][1]
fn_layers = {
    "api.zip": deps_u + media_u,
    "ingest_worker.zip": deps_u + media_u,
    "report_worker.zip": deps_u + agent_u,
}
for fn_zip, layer_u in fn_layers.items():
    combined_u = layer_u + sizes[fn_zip][1]
    print(f"  combined unpacked (layers + {fn_zip}): {combined_u / (1024*1024):.2f} MB / 250.00 MB")
    if combined_u > MAX_UNZIPPED:
        raise SystemExit(f"ERROR: layers + {fn_zip} unpacked exceeds 250 MB limit ({combined_u} bytes)")
    if sizes[fn_zip][0] > MAX_DIRECT_ZIP:
        print(f"  NOTE: {fn_zip} exceeds 50 MB direct upload threshold; deploy via S3 artifacts_bucket")
for layer_name in ["deps_layer.zip", "media_layer.zip", "agent_layer.zip"]:
    if sizes[layer_name][0] > MAX_DIRECT_ZIP:
        print(f"  NOTE: {layer_name} exceeds 50 MB direct upload threshold; deploy via S3 artifacts_bucket")
PY

rm -rf "$WORK_DIR"
ls -lh "$OUT_DIR"
