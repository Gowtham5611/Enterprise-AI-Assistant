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
- Incomplete multipart uploads abort after **1 day**.
- Direct pre-signed PUT URLs enforce extension validation (`.pdf`, `.docx`, `.xlsx`, `.txt`), a `10 MB` file cap in cloud mode, and a `50`-document per-user quota.

## 4. Resource Policy Check (`scripts/resource_policy_check.py`)

CI runs `scripts/resource_policy_check.py` against `terraform show -json plan.out` and the `.tf` source directory before deployment. It enforces an approved set of AWS resource types so the footprint stays serverless and minimal.

## 5. Teardown

1. Empty the S3 bucket: `aws s3 rm s3://<bucket-name> --recursive`
2. Run `make infra-destroy` inside `infra/terraform`
3. Optionally destroy `infra/bootstrap` after remote state is no longer needed.
