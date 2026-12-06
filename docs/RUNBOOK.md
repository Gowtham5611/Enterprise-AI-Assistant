# Operations Runbook

## 1. Common Failures & Triage
- **Backend refuses to start in production**: Check `ENVIRONMENT=production` startup validation (`app/config.py`). Ensure `JWT_SECRET_KEY` is >= 32 chars and non-default, `MINIO_SECRET_KEY != minioadmin`, and `ALLOW_LOCAL_FALLBACKS=false`.
- **Documents stuck in `queued`**: Verify Celery worker is running (`docker compose logs worker`) and Redis is healthy (`/api/v1/health/deep`).
- **Ollama slow or model missing**: Check `docker compose logs ollama`; first start pulls `llama3.2:3b`. Switch to `LLM_PROVIDER=gemini` in `.env` for faster CPU-only responses.

## 2. Reindexing All Documents
After promoting a new embedding model or restoring from backup:
```bash
docker compose exec backend python scripts/reindex.py
```

## 3. Rotating JWT Secrets (Zero-Downtime)
1. Copy current `JWT_SECRET_KEY` into `JWT_PREVIOUS_SECRET_KEY` in `.env`.
2. Generate a new 64-char hex secret for `JWT_SECRET_KEY`.
3. Restart `backend`: existing tokens signed with the previous key remain valid until expiry (15m), while new tokens use the new key.
4. Remove `JWT_PREVIOUS_SECRET_KEY` after 7 days.

## 4. Scaling Celery Workers
```bash
docker compose up -d --scale worker=3
```

## 5. Backup & Restore
```bash
./scripts/backup.sh ./backups/latest
./scripts/restore.sh ./backups/latest
```
