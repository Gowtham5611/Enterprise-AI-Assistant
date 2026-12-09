# Changelog

All notable releases for the **Enterprise AI Knowledge & Research Assistant** serverless AWS platform.

## [v1.0.9] - 2026-12-08
### Hardening & Reliability
- Removed distribution-wide CloudFront `custom_error_response` overrides so `/api/*` `403` and `404` JSON responses pass cleanly instead of returning `/404.html`.
- Added `/admin` rewrite (`-> /admin/users.html`) in the CloudFront static-routes function and `frontend/src/app/admin/page.tsx`.
- Extended API Lambda timeout (`60s`) and CloudFront origin read timeout (`60s`) for long detailed RAG responses.
- Fixed IAM `ssm:GetParametersByPath` scope in `infra/terraform/iam.tf` to allow both the prefix ARN and `prefix/*`, cutting cold-start SSM roundtrips, and lazy-loaded agent/report dependencies in API routes.
- Made `GEMINI_EMBEDDING_MODEL`, `GEMINI_CHAT_MODEL`, and `EMBEDDING_DIMENSION` unified configuration values with Qdrant collection dimension verification on `/ready`.
- Added exponential-backoff retries across Gemini/Groq LLM and embedding calls, plus cross-document duplicate reuse in `pipeline.py` for pre-signed S3 uploads.
- Added `concurrency: deploy-production` and `timeout-minutes: 25` to `.github/workflows/deploy.yml`, lock-recovery docs in `docs/OPERATIONS.md`, read-only `viewer` role + `scripts/seed_viewer.py`, and `scripts/live_verify.py` (10-scenario live E2E suite).

## [v1.0.8] - 2026-12-08
- Switched `GeminiEmbeddingProvider` from deprecated `text-embedding-004` to `gemini-embedding-001` (`output_dimensionality: 768`).
- Updated `scripts/smoke_test.py` `/chat` payload (`mode: concise`) and `/api/health` (`healthy` status).

## [v1.0.6 – v1.0.7] - 2026-12-08
- Added `aws_lambda_permission.api_url_invoke` (`lambda:InvokeFunction`) for Function URL invocation.
- Preserved `*.dist-info` metadata and added `sqlalchemy[asyncio]` (`greenlet`) in `scripts/build_lambda.sh`; made `redis` and `celery` imports lazy in API routes.
- Deployed CloudFront distribution `E1LFDAXBNPAXRX` (`https://d1rtsw1l7oxz13.cloudfront.net`) and synced static frontend bundle to S3 `site/`.

## [v1.0.3 – v1.0.5] - 2026-12-08
- Restored `GIT_DEFAULT_HASH: sha256` alongside standard `actions/checkout@v4` for SHA-256 repository checkouts.
- Updated OIDC trust policy in `infra/bootstrap/main.tf` to accept ID-qualified GitHub `sub` claims.
- Replaced per-function `reserved_concurrent_executions` with SQS `scaling_config { maximum_concurrency = 2 }` to align with AWS account concurrency quota (`10`).

## [v1.0.1 – v1.0.2] - 2026-12-07
- Initial serverless AWS architecture (`infra/bootstrap/`, `infra/terraform/`), S3 pre-signed URLs, SQS ingest/report Lambda workers, DynamoDB TTL cache/jobs/rate-limits, and Next.js static export.
