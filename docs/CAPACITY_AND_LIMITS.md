# Service Quotas, Limits & Capacity Planning

Technical capacity limits, concurrency controls, and retention settings configured across the serverless architecture.

| Component | Configured Setting | Operational Purpose |
| --- | --- | --- |
| **API Lambda (`arm64`)** | 512 MB RAM, 29 s timeout, reserved concurrency `5` | Bounds tail memory, prevents upstream saturation of Neon Postgres & LLM APIs under burst traffic. |
| **Ingest Trigger Lambda (`arm64`)** | 128 MB RAM, 15 s timeout | Validates S3 `ObjectCreated` keys under `uploads/` (`<= 10 MB`) and dispatches SQS jobs cleanly without DB connections. |
| **Ingest Worker Lambda (`arm64`)** | 1024 MB RAM, 300 s timeout, reserved concurrency `2` | Applies backpressure against Qdrant Cloud and embedding API rate limits while handling multi-page PDF/Office parsing. |
| **Report Worker Lambda (`arm64`)** | 1024 MB RAM, 900 s timeout, reserved concurrency `1` | Isolates long-running LangGraph multi-agent synthesis and PDF rendering from interactive chat capacity. |
| **Amazon SQS (+ DLQs)** | 20 s long polling (`receive_wait_time_seconds = 20`), `batch_size = 1`, `maxReceiveCount = 3` | Eliminates empty polling loops, ensures granular retry accounting via `ReportBatchItemFailures`. |
| **Amazon DynamoDB** | On-demand `PAY_PER_REQUEST`, TTL enabled (`jobs`, `cache`, `ratelimit`) | Automatic cleanup of expired rate-limit windows, semantic cache vectors (3600 s TTL), and 7-day job metadata. |
| **Amazon S3** | Single bucket (`site/`, `uploads/`, `reports/`), SSE-S3 `AES256`, 30-day object expiry | Pre-signed PUT uploads bypass Lambda 6 MB payload limits; multipart aborts after 1 day. |
| **CloudWatch Logs & Alarms** | 7-day log retention, `LOG_LEVEL=INFO`, 8 metric alarms | Keeps log storage bounded while alerting on errors, throttles, 5xx responses, DLQ buildup, and spend thresholds. |
| **CloudFront (`PriceClass_200`)** | `/*` -> S3 OAC (`CachingOptimized`), `/api/*` -> Lambda Function URL (`CachingDisabled`) | Same-origin HTTPS routing removes cross-origin preflight overhead and caches hashed static bundles cleanly. |

## External Service Connections

- **Neon PostgreSQL**: Uses SQLAlchemy `NullPool` in Lambda (`backend/app/db/session.py`) with TLS (`ssl=require`) over Neon's pooled endpoint so stateless invocations never exhaust connection limits.
- **Qdrant Cloud**: Stores 768-d dense + sparse BM25 vectors (`enterprise_chunks`) keyed deterministically (`uuid5`) to prevent duplicates across retries.
- **LLM & Embedding Providers**: Configurable via `LLM_BACKEND` (`gemini` | `groq` | `openai`) and `EMBEDDING_BACKEND` (`gemini` | `openai`), using HTTPS without VPC NAT hops.
- **Langfuse**: Asynchronous LLM trace export when keys are configured in SSM.
