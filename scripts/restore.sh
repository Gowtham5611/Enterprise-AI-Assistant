#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${1:?Usage: restore.sh <backup_dir>}"

echo "[restore] Restoring PostgreSQL from $BACKUP_DIR/postgres.sql..."
docker compose exec -T postgres psql -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-enterprise_ai}" < "$BACKUP_DIR/postgres.sql"

echo "[restore] Restoring MinIO data..."
docker compose run --rm -v "$(pwd)/$BACKUP_DIR:/backup" --entrypoint sh minio -c "tar xzf /backup/minio_data.tar.gz -C /data"

echo "[restore] Reindexing Qdrant vectors from restored database..."
docker compose exec -T backend python scripts/reindex.py

echo "[restore] Complete."
