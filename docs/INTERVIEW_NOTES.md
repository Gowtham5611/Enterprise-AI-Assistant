# Architecture & Engineering Design Notes

## Service Selection Rationales (Service -> Why Used -> Alternative Rejected)

1. **AWS Lambda (`arm64` zip + Function URL) + Amazon CloudFront**
   - *Why used*: Scale-to-zero compute with low operational overhead, automatic scaling under burst traffic, and CloudFront HTTPS termination fronting both S3 static bundles (`/*`) and the FastAPI Lambda (`/api/*`) on the same origin without CORS complexity.
   - *Alternative rejected*: **Self-managed VM (`EC2`) + Nginx + separate API Gateway/ALB**. Requires OS patching, host provisioning, process supervision, and multi-hop gateway configuration.

2. **Amazon S3 (Single Bucket + Pre-Signed PUT URLs)**
   - *Why used*: Direct browser-to-S3 uploads keep large binary payloads out of the API compute path and pair cleanly with prefix-based lifecycle expiration (`uploads/`, `reports/`).
   - *Alternative rejected*: Streaming multi-MB files through FastAPI buffers or attaching block storage volumes to stateless workers.

3. **S3 ObjectCreated Trigger -> Amazon SQS (+ DLQ `maxReceiveCount=3`) -> Worker Lambdas**
   - *Why used*: Decouples fast API confirmation (`< 200 ms`) from asynchronous document parsing, vector indexing, and multi-agent report generation (up to 15 min in `report_worker`). Failed deliveries isolate cleanly in DLQs with partial batch failure reporting.
   - *Alternative rejected*: Running document ingestion synchronously inside HTTP request handlers (risks client timeouts) or maintaining dedicated queue brokers in serverless mode.

4. **Amazon DynamoDB (`jobs`, `cache`, `ratelimit` with TTL)**
   - *Why used*: Serverless state store for async job tracking (`PENDING_UPLOAD -> QUEUED -> PROCESSING -> READY/FAILED`), fixed-window rate limit counters, and semantic cache lookups with automatic native TTL expiration and zero VPC attachment.
   - *Alternative rejected*: Operating a stateful in-memory cluster inside private VPC subnets across stateless Lambda executions.

5. **SSM Parameter Store (SecureString) + GitHub OIDC**
   - *Why used*: Simpler, serverless-native configuration hierarchy (`/enterprise-rag/prod/...`) loaded once per cold start alongside GitHub OIDC short-lived federation instead of static IAM access keys.
   - *Alternative rejected*: Embedding secrets in build artifacts or storing long-lived credentials in CI variables.

6. **External Managed Services (Neon PostgreSQL + Qdrant Cloud + Gemini / Groq APIs)**
   - *Why used*: HTTPS-accessible relational metadata and hybrid vector search allow Lambda functions to execute outside a VPC without ENI startup overhead or NAT hops.
   - *Alternative rejected*: VPC-bound database clusters requiring VPC subnets, ENI provisioning, and NAT routing.

---

## Likely Interview Questions & Short Answers

1. **Why choose a serverless Lambda + CloudFront architecture over container instances on EC2?**
   - *Answer*: Compiling the React frontend to a static S3 bundle behind CloudFront and wrapping FastAPI with Mangum behind a Lambda Function URL gives automatic TLS, scale-to-zero elasticity, per-function isolation, and minimal operational surface without OS or container runtime maintenance.

2. **How did you solve Lambda cold starts, connection pooling, and package size limits?**
   - *Answer*: Three mechanisms: (a) keeping Lambdas outside any VPC to avoid ENI attachment delays, (b) lazy-importing optional local ML/OCR modules so the `arm64` deployment package relies on pure-Python parsers (`pypdf`, `python-docx`, `openpyxl`) and HTTPS API embeddings under AWS Lambda's 250 MB unzipped threshold, and (c) configuring SQLAlchemy with `NullPool` when `DEPLOY_MODE=aws` (`backend/app/db/session.py`) so ephemeral invocations never exhaust database connections.

3. **How is SQS ingestion made idempotent?**
   - *Answer*: Ingestion computes a SHA-256 `content_hash` for every uploaded document. In `pipeline.py`, matching `status == "indexed"` + `content_hash` skips duplicate work, and `vector_store.py` assigns deterministic `uuid5(NAMESPACE_DNS, f"{doc_hash}:{chunk_index}")` point IDs preceded by cleanup. Workers use `batch_size = 1` and `ReportBatchItemFailures` so retries remain isolated and duplicate-safe.

4. **Why use DynamoDB for caching, job state, and rate limiting in cloud mode?**
   - *Answer*: Extracting a small `CacheBackend` (`RedisCacheBackend` locally, `DynamoDBCacheBackend` in AWS) and `JobStatusStore` lets rate-limit counters (`ADD`), semantic cache entries, and job progress work over HTTPS from stateless Lambdas with native TTL expiration and no VPC networking dependencies.

5. **How does `scripts/resource_policy_check.py` work in CI/CD?**
   - *Answer*: Before `terraform apply`, `scripts/resource_policy_check.py` inspects `terraform show -json plan.out` and static `.tf` files, enforcing an approved set of AWS resource types so the footprint stays strictly serverless and minimal (rejecting non-serverless compute, managed NAT/VPC gateways, or `vpc_config` blocks on Lambdas).

6. **What telemetry, latency, and RAG quality numbers have you measured?**
   - *Answer*: In the 30-question RAGAS evaluation (`training/evaluate.py --no-db`), the pipeline measured **0.9829** faithfulness, **0.9840** context recall, **0.7815** context precision, and **0.8200** Recall@5 (`passed: true`). Optimizing Qdrant collection caching, parallel dense/sparse retrieval, immediate SSE `status` emission, rule-based follow-up routing, and inline lexical faithfulness with async post-stream verification reduced local single-doc `firstStatus` p95 from `22,191 ms` to `95.8 ms`, all-docs `total` p50 from `375.6 ms` to `269.0 ms`, and bumped the AWS API Lambda (`arm64`) to `1024 MB` from `512 MB` (`Init Duration` baseline was `3.69 s p50 / 6.08 s p95`).

7. **How do you prevent Next.js static-export hard reloads during first-message chat streaming?**
   - *Answer*: Calling `router.replace('/chat/' + newId)` on an S3/CloudFront static export where `/chat/<uuid>` is not pre-rendered in `generateStaticParams` causes Next.js to fetch a missing RSC `.txt` payload and trigger a full browser reload. Instead, `ChatWorkspace` seeds React Query's `['conversation', newId]` cache and updates the URL in-place with `window.history.replaceState`, keeping active token streaming and `useStickToBottom` scroll position unbroken.
