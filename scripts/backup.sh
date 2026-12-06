#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${1:-./backups/$(date +%Y%m%d_%H%M%S)}"
mkdir -p "$BACKUP_DIR"

echo "[backup] Dumping PostgreSQL..."
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-postgres}" "${POSTGRES_DB:-enterprise_ai}" > "$BACKUP_DIR/postgres.sql"

echo "[backup] Creating Qdrant snapshot..."
curl -sf -X POST "http://localhost:6333/collections/${QDRANT_COLLECTION:-enterprise_chunks}/snapshots" > "$BACKUP_DIR/qdrant_snapshot.json"

echo "[backup] Archiving MinIO data volume..."
docker compose run --rm -v "$(pwd)/$BACKUP_DIR:/backup" --entrypoint sh minio -c "tar czf /backup/minio_data.tar.gz -C /data ."

echo "[backup] Complete: $BACKUP_DIR"
