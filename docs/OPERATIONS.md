# Operations & Monitoring Runbook

Operational runbook covering observability, alarms, DLQ recovery, lifecycle management, and resource guardrails for the serverless AWS deployment.

## 1. Logging, Metrics & Alarms

- **Structured JSON Logs**: Application handlers emit JSON logs containing `request_id` and `user_id` via `structlog`.
- **CloudWatch Log Retention**: All four Lambda log groups (`/aws/lambda/enterprise-rag-prod-*`) enforce a **7-day retention** policy and default to `LOG_LEVEL=INFO`.
- **CloudWatch Alarms & Cost Alerting (SNS -> Email)**:
  1. `api-errors` (`AWS/Lambda Errors > 0`)
  2. `ingest-errors` (`AWS/Lambda Errors > 0`)
  3. `report-errors` (`AWS/Lambda Errors > 0`)
  4. `ingest-dlq-depth` (`AWS/SQS ApproximateNumberOfMessagesVisible > 0`)
  5. `report-dlq-depth` (`AWS/SQS ApproximateNumberOfMessagesVisible > 0`)
  6. `api-throttles` (`AWS/Lambda Throttles > 0`)
  7. `api-5xx` (`AWS/Lambda Url5xxCount > 0`)
  8. `spend-alert` (`AWS/Billing EstimatedCharges > 1.0 USD` in `us-east-1`) + **AWS Budgets** monthly spend alert (`1.0 USD` threshold at 80% actual / 100% forecasted).

## 2. SQS Dead-Letter Queue (DLQ) Triage

1. Both `enterprise-rag-prod-ingest` and `enterprise-rag-prod-report` move messages to their DLQ after `maxReceiveCount = 3` failed attempts.
2. Inspect the failing `document_id` or `job_id` in CloudWatch Logs (`ingest_worker_failed` / `report_worker_failed`) or DynamoDB `enterprise-rag-prod-jobs`.
3. Once root cause is resolved, start a DLQ redrive (`aws sqs start-message-move-task`) or re-trigger `/api/v1/documents/{id}/reprocess`.

## 3. S3 Object Lifecycle & Limits

- Uploads under `uploads/` and generated reports under `reports/` automatically expire after **30 days**.
- Ephemeral chat image attachments under `uploads/chat/` expire after **1 day**.
- Derived page previews and cropped visual thumbnails under `derived/` expire after **90 days**.
- Incomplete multipart uploads abort after **1 day**.
- Direct pre-signed PUT URLs enforce extension validation (`.pdf`, `.docx`, `.pptx`, `.xlsx`, `.txt`, `.png`, `.jpg`, `.jpeg`, `.webp`), a `10 MB` document cap (`5 MB` per chat image attachment) in cloud mode, and per-user document/storage quotas.

## 4. Resource Policy Check (`scripts/resource_policy_check.py`)

CI runs `scripts/resource_policy_check.py` against `terraform show -json plan.out` and the `.tf` source directory before deployment. It enforces an approved set of AWS resource types so the footprint stays serverless and minimal.

## 5. Terraform State Lock Recovery

Deployments use S3 native locking (`use_lockfile = true`) and CI concurrency serialization (`group: deploy-production`, `cancel-in-progress: false`). If a runner terminates mid-apply and leaves a lock behind:

1. Check the lock object in S3:
   ```powershell
   aws s3 ls s3://<tfstate-bucket>/enterprise-rag/prod/
   aws s3 cp s3://<tfstate-bucket>/enterprise-rag/prod/terraform.tfstate.tflock -
   ```
2. Verify no active `Deploy Serverless AWS` workflow is running in GitHub Actions, then release cleanly:
   ```powershell
   cd infra\terraform
   terraform init -backend-config="bucket=<tfstate-bucket>" -backend-config="key=enterprise-rag/prod/terraform.tfstate" -backend-config="region=ap-south-1"
   terraform force-unlock -force <LOCK_ID>
   ```
3. If `force-unlock` is unavailable, remove only the lock object (`aws s3 rm s3://<tfstate-bucket>/enterprise-rag/prod/terraform.tfstate.tflock`) — never delete `terraform.tfstate`.

## 6. Teardown

1. Empty the S3 bucket: `aws s3 rm s3://<bucket-name> --recursive`
2. Run `make infra-destroy` inside `infra/terraform`
3. Optionally destroy `infra/bootstrap` after remote state is no longer needed.

## 7. Provider Rate Limits & Resumable Large-Document Ingestion

- **Shared Token Budget (`EmbeddingRateLimiter`)**: Ingestion and chat query embeddings share a per-UTC-minute token budget tracked atomically in DynamoDB (`DYNAMODB_RATELIMIT_TABLE`) across all concurrent Lambda instances (Redis / in-memory locally):
  - `GEMINI_EMBED_TPM_BUDGET` (default `24000` tokens per minute)
  - `GEMINI_EMBED_QUERY_RESERVE` (default `3000` tokens per minute reserved exclusively for chat queries so document indexing cannot starve interactive Q&A)
  - `GEMINI_EMBED_BATCH_SIZE` (default `32` chunks per batched `embed_content` call)
- **Retry Hints & Incremental Persistence**: HTTP `429` responses honor `RetryInfo.retryDelay` (plus jitter) and persist every embedded batch to Qdrant immediately (`text_hash` + deterministic `uuid5` IDs). Retries and continuations skip already-stored points and identical owner chunks.
- **SQS Continuations**: When remaining Lambda execution time drops below `INGEST_SAFETY_MARGIN_SECONDS` (default `45`), the ingest worker enqueues a delayed continuation message (`INGEST_CONTINUATION_DELAY_SECONDS=60`, up to `INGEST_MAX_CONTINUATIONS=20`) and deletes the current message so DLQ `maxReceiveCount=3` is not consumed.
- **Vision Rate Limits & Media Layer**: Image/PDF visual extraction calls are governed by `VISION_RPM_BUDGET` (default `8` requests/minute) and `VISION_TPM_BUDGET` (default `24000` tokens/minute) through `ProviderRateLimiter` (`MAX_VISION_ITEMS_PER_DOC=30` per document). Binary arm64 dependencies (`pymupdf`, `pillow`, `zxing-cpp`) are packaged in a dedicated `media_layer.zip` (`aws_lambda_layer_version.media`) attached to the API and ingest worker Lambdas to respect S3 layer and unpacked deployment ceilings.
- **Public Registration Guard**: In `DEPLOY_MODE=aws`, `REGISTRATION_MODE` defaults to `approval` (`pending` accounts require administrator approval in `/admin/users`) to protect shared embedding, vision, and LLM rate limits.
