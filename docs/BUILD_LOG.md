# Build Log — Serverless AWS Layer

Running log of implementation, verification, and known limitations across phases.

## Phase 1 — Config, Flags & Storage/Cache/Queue Abstractions (DONE)
- Added deployment mode switches in `backend/app/config.py`: `DEPLOY_MODE`, `STORAGE_BACKEND`, `QUEUE_BACKEND`, `CACHE_BACKEND`, `SECRETS_BACKEND`, `LLM_BACKEND`, `EMBEDDING_BACKEND`, `GROQ_API_KEY`, `QDRANT_API_KEY`, DynamoDB tables, S3/SQS settings, and upload/document caps.
- Created `backend/app/storage/` (`base.py`, `local.py`, `s3.py`, `__init__.py`) and delegated `backend/app/services/storage.py` as a compatibility shim.
- Created `backend/app/core/secrets.py` (`EnvSecretsProvider` + cached `SSMParameterStoreProvider`).
- Created `backend/app/services/cache_backend.py` (`RedisCacheBackend` + `DynamoDBCacheBackend` with TTL) and `backend/app/services/job_store.py` (`LocalJobStore` + `DynamoDBJobStore` with TTL).
- Created `backend/app/services/queue_backend.py` (`CeleryQueueBackend` + `SQSQueueBackend`).
- **Verified**: `test_s3_storage.py`, `test_secrets_provider.py`, `test_cache_and_jobs.py` (**8 passed**).

## Phase 2 — Lambda API, Async Jobs & Static Frontend (DONE)
- Added `backend/app/lambda_handler.py` (`Mangum(app, lifespan="off")`).
- Configured SQLAlchemy `NullPool` in AWS/Lambda mode and Neon `sslmode=require` normalization (`backend/app/db/session.py`), plus lazy `pandas` import in `text_to_sql.py`.
- Added `GroqProvider`, honored `LLM_BACKEND` / `EMBEDDING_BACKEND`, and added lexical/hash fallbacks in `reranker.py` and `embeddings.py` for compact Lambda zips.
- Added `POST /api/v1/documents/upload-url`, `POST /api/v1/documents/confirm`, `GET /api/v1/jobs/{job_id}`, `/ready`, `/api/health`, `/api/ready`, plus SQS queuing in `agents.py` and `research.py`.
- Configured Next.js static export (`NEXT_OUTPUT=export`), dynamic route `generateStaticParams`, direct S3 pre-signed PUT upload fallback, and async job polling.
- **Verified**: `test_lambda_api.py` (**3 passed**), frontend `tsc --noEmit`, `npm run lint`, `vitest run` (**3 passed**), `NEXT_OUTPUT=export npm run build` (**22/22 routes**).

## Phase 3 — Worker Lambdas, Idempotency & LocalStack (DONE)
- Created `lambda/ingest_trigger/handler.py` (no DB calls), `lambda/ingest_worker/handler.py`, `lambda/report_worker/handler.py`, and `backend/app/workers/sqs_consumer.py`.
- Added `pypdf` PDF fallback in `parsers.py`, idempotent `content_hash` skip in `pipeline.py`, and deterministic `uuid5` Qdrant IDs in `vector_store.py`.
- Created `docker-compose.localstack.yml`, `scripts/init_localstack.sh`, and `scripts/build_lambda.sh`.
- **Verified**: `test_sqs_lambda.py`, `test_health_and_logging.py`, `test_ingestion_reliability.py` (**10 passed**).

## Phases 4–5 — Terraform Remote State Bootstrap, CI/CD & Production Readiness (DONE)
- Split Terraform into `infra/bootstrap/` (S3 remote state bucket + GitHub OIDC provider & deploy role) and `infra/terraform/` (S3 remote backend, S3 bucket, CloudFront OAC + security response headers policy, SQS + DLQs, DynamoDB TTL tables, SSM SecureString placeholders, 4 arm64 Lambdas outside VPC, CloudWatch logs/alarms, AWS Budgets spend alert).
- Renamed policy checker to `scripts/resource_policy_check.py` (`test_resource_policy_check.py`), split workflows into `.github/workflows/ci.yml` and `.github/workflows/deploy.yml`, added `docs/DEPLOYMENT.md`, `docs/OPERATIONS.md`, `docs/CAPACITY_AND_LIMITS.md`, `scripts/migrate.ps1`, `scripts/migrate.sh`, `scripts/init_qdrant.py`, `scripts/seed_admin.py`, and `scripts/smoke_test.py`.
- Hardened `/docs` & `/openapi.json` disablement when `DEPLOY_MODE=aws`.
