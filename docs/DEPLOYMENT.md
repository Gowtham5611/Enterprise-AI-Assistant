# Deployment Guide

## 1. Single VM Deployment (Docker Compose + Nginx + HTTPS)

1. Provision a Linux VM (Ubuntu 24.04, >= 8 GB RAM for local Ollama, or 4 GB RAM if using `LLM_PROVIDER=gemini`).
2. Clone the repository and configure production secrets:
   ```bash
   cp .env.example .env
   # Edit .env:
   # ENVIRONMENT=production
   # JWT_SECRET_KEY=<64-char random hex>
   # POSTGRES_PASSWORD=<strong password>
   # MINIO_ACCESS_KEY=<strong key>
   # MINIO_SECRET_KEY=<strong secret>
   # CORS_ORIGINS=["https://your-domain.com"]
   ```
3. Start the production stack (Nginx on port 80, no dev mounts, resource limits, SSE buffering off):
   ```bash
   docker compose -f docker-compose.prod.yml up --build -d
   ```
4. Terminate TLS with **Caddy** or **Certbot** in front of port 80 (e.g., Caddyfile: `your-domain.com { reverse_proxy localhost:80 }`).

## 2. Lightweight Demo on Render or Railway
- **Backend + Worker**: Deploy `backend/Dockerfile` as two services (Web Service `uvicorn app.main:app` + Background Worker `celery -A app.workers.celery_app worker`), using managed Postgres + Redis + Qdrant Cloud + S3/R2, and `LLM_PROVIDER=gemini`.
- **Frontend**: Deploy `frontend/Dockerfile` with `NEXT_PUBLIC_API_URL=https://your-backend.onrender.com/api/v1`.

## 3. Future Kubernetes Path
- Package `backend`, `worker`, `frontend`, and `nginx` as Helm charts with HPA on `worker` driven by Redis queue length, StatefulSets for Postgres/Qdrant/MinIO (or managed cloud equivalents), and ExternalSecrets for JWT/API keys.
