# Enterprise AI Knowledge & Research Assistant

**Permission-aware RAG, Multi-Agent Research, and Serverless Cloud Knowledge Platform**

[![CI](https://github.com/Gowtham5611/Enterprise-AI-Assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/Gowtham5611/Enterprise-AI-Assistant/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.11x-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-14-000000?logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Qdrant](https://img.shields.io/badge/Qdrant-Vector_DB-DC244C)
![AWS Serverless](https://img.shields.io/badge/AWS-Serverless_Lambda-FF9900?logo=amazonaws&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

Enterprise AI Knowledge & Research Assistant enables teams to **upload internal documents (PDF, DOCX, XLSX, CSV, TXT, MD) and ask questions through a citation-backed chat and multi-agent research workspace**. Answers are grounded strictly in retrieved evidence with page-level citations and retrieval-time RBAC isolation. The platform runs identically on local Docker Compose (`DEPLOY_MODE=local`) and event-driven AWS Serverless infrastructure (`DEPLOY_MODE=aws`).

- **Live demo**: Set `LIVE_URL` from `terraform output -raw cloudfront_url` (`make show-url`) or configure a custom domain — see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#logging-in) (`[Live demo](https://${LIVE_URL})`).

---

## System Architecture

![Enterprise AI Serverless Architecture](docs/architecture.png)

Four color-coded flows make the system easy to trace end to end:

1. **Edge UI & Static Hosting (Blue)**: Users access the Next.js 14 static SPA over a single Amazon CloudFront HTTPS endpoint (`*.cloudfront.net` or optional `CUSTOM_DOMAIN` + ACM TLS 1.2). CloudFront attaches security headers, handles client-side SPA routes, and fetches static files from private S3 `site/` via Origin Access Control (OAC).
2. **Pre-signed Upload & Resumable Ingestion (Amber / Pink)**: Uploads go directly from the browser to S3 `uploads/` via short-lived pre-signed `PUT` URLs. S3 object events invoke `ingest_trigger` (128 MB) to validate type/size and enqueue a job in SQS. `ingest_worker` (1024 MB, 300s) parses the file, strips repeated headers, coordinates batches under a shared DynamoDB `EmbeddingRateLimiter` (`24k` tokens/min with a `3k` chat query reserve), upserts `uuid5` points incrementally to Qdrant, and re-enqueues a `60s` SQS continuation message if remaining Lambda runtime drops below the safety margin.
3. **Permission-Filtered RAG Chat (Purple)**: CloudFront proxies `/api/*` directly to the FastAPI + Mangum `API` Lambda Function URL (`60s` timeout). Requests authenticate via JWT (admin-provisioned in AWS mode), enforce DynamoDB fixed-window rate limits, run dense + sparse BM25 retrieval in Qdrant with owner/role RBAC payload filters, and stream cited answers over SSE from Gemini or Groq.
4. **Async Multi-Agent Reports & Observability (Teal / Slate)**: Long-running `/agents/run` and `/research/*` tasks enqueue messages to the SQS `report` queue and return a job ID immediately for UI polling. `report_worker` (1024 MB, 900s) executes the LangGraph supervisor graph (`research`, `analysis`, `data`, `report`), exports PDF/DOCX artifacts to S3 `reports/`, and updates DynamoDB job state while CloudWatch alarms and SSM SecureString parameters govern runtime operations.

The architecture separates low-latency API/chat serving from event-driven ingestion and long-running research execution using toggleable infrastructure adapters (`STORAGE_BACKEND`, `QUEUE_BACKEND`, `CACHE_BACKEND`, `SECRETS_BACKEND`, `LLM_BACKEND`):

| Layer | Local / Docker (`DEPLOY_MODE=local`) | AWS Serverless (`DEPLOY_MODE=aws`) | Responsibilities |
|---|---|---|---|
| **Frontend** | Next.js 14 standalone (`localhost:3000`) | Static export on **S3** behind **CloudFront** (OAC) | Chat with SSE streaming & citations, document browser, research studio, admin portal |
| **API** | FastAPI (`uvicorn`, port 8000) | **AWS Lambda** (`arm64`, Mangum) + Function URL | JWT auth with refresh rotation, RBAC, pre-signed URLs, hybrid RAG, MCP tools |
| **Workers** | Celery + Redis (or in-process `local_worker`) | **S3 Events -> SQS (+ DLQ) -> Lambda** (`ingest_worker`, `report_worker`) | Parsing, chunking, SHA-256 deduplication, Document Cards, batch embeddings, report runs |
| **Relational DB** | PostgreSQL 16 (SQLite in DEV MODE) | Managed Postgres (e.g., **Neon** with `NullPool` + TLS) | Users, document metadata, permissions, conversations, audit logs, feedback |
| **Vector Store** | Qdrant (`localhost:6333` or embedded) | **Qdrant Cloud** (`enterprise_chunks`) | Dense + sparse BM25 vectors with retrieval-time permission payload filters |
| **Cache / State** | Redis 7 (`FakeRedis` in DEV MODE) | **DynamoDB** TTL tables (`jobs`, `cache`, `ratelimit`) | Async job tracking, permission-scoped semantic cache, rate limits, token revocation |
| **Object Storage** | MinIO (`localhost:9000` or `.local_storage`) | Private encrypted **Amazon S3** (`site/`, `uploads/`, `reports/`) | Static web assets, pre-signed direct document uploads, generated DOCX/PDF reports |
| **Config / Secrets** | `.env` environment variables | **AWS SSM Parameter Store** (`SecureString`) | Runtime database DSNs, JWT keys, and external API credentials |
| **Policy & IaC** | Docker Compose | **Terraform** (`infra/terraform` + `infra/bootstrap`) + GitHub OIDC | Reproducible provisioning enforced by `scripts/resource_policy_check.py` |

- **Documentation**: See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the live deployment runbook, [docs/OPERATIONS.md](docs/OPERATIONS.md) for alarms and state-lock recovery, [docs/EVALUATION.md](docs/EVALUATION.md) for RAGAS & retrieval evaluation benchmarks, [docs/CAPACITY_AND_LIMITS.md](docs/CAPACITY_AND_LIMITS.md) for quotas and capacity planning, [docs/CHANGELOG.md](docs/CHANGELOG.md) for release notes, and [infra/terraform/README.md](infra/terraform/README.md) for Terraform modules.

### Quick Start (Local, LocalStack, & AWS Serverless)
- **Local Docker Compose (no AWS required)**: `make local-up` (or `docker compose up --build -d`)
- **LocalStack Emulation (S3 / SQS / DynamoDB)**: `make localstack-up` (`localhost:4566`, auto-initializes bucket, queues/DLQs, and DynamoDB TTL tables)
- **Build arm64 Lambda Bundles & Static Frontend**: `./scripts/build_lambda.sh` and `NEXT_OUTPUT=export NEXT_PUBLIC_API_URL=/api/v1 npm run build`
- **Production AWS Deployment**: Follow the step-by-step runbook in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (bootstrap state & OIDC -> SSM parameters -> Neon migrations -> Qdrant init -> GitHub Actions `Deploy` -> `scripts/smoke_test.py`).

---

## Key Features and Engineering Highlights

### 1. Grounded RAG Chat (`/chat`)
- Server-sent-events streaming, so the first words appear quickly.
- Every answer carries **citations** (`[file, page]`) with `document_id` and `doc_version` metadata that open the exact source page text (or extracted figure image) in a side panel.
- **Retrieval Inspector** shows the retrieved chunks, scores and per-stage timings; an `answer generated by <model>` badge, a **DEV MODE** / LLM availability banner, and live indexing warnings (`"FINAL_REPORT.pdf is still indexing: 40%"`) make system state visible instead of silent.
- If the evidence is missing, the assistant answers *"I could not find this in the available documents."* instead of guessing.
- Conflicting values across document versions are reported side by side with both citations.
- Permission-scoped Redis semantic cache (cosine >= 0.95), thumbs up/down feedback, conversation history and Markdown export.

### 2. Document Ingestion Pipeline (`/documents`)
- Multi-file drag-and-drop upload (magic-byte validation, size limits, ZIP-bomb protection) into MinIO / local storage.
- Live stage & progress tracking: `queued → parsing (page n/N) → chunking → embedding (batch n/M) → indexed` (or `failed` with an error message and Retry button), polled in real time in the UI.
- PDF parsing with PyMuPDF (two-column layout handling, repeated header/footer stripping) and **parallel pytesseract OCR only for pages without text**; DOCX, XLSX/CSV (tables kept intact), TXT and MD.
- Section-aware chunking (500-700 tokens, 100 overlap) with the document name, page and section stored in every chunk, plus SHA-256 content-hash deduplication.
- **Document Cards**: structured, span-verified summaries per document (title, authors, guide, dataset, models, metrics) for metadata-style questions.
- Placeholder down-weighting (for example `[Guide Name]`, `Student Name 1`) and duplicate/version detection.

### 3. Hybrid Retrieval, Reranking and Guardrails
- Query classifier (metadata, list/summary, numeric, comparison, unanswerable) controls retrieval depth.
- `BAAI/bge-small-en-v1.5` dense vectors + `fastembed` BM25, fused with **Reciprocal Rank Fusion**, then a **cross-encoder reranker** (`BAAI/bge-reranker-base`, ONNX `fastembed` backend on CPU).
- Prompt-injection stripping on retrieved text, optional PII masking, and an async post-streaming faithfulness verifier that checks claims against the cited chunks.

### 4. Role-Based Document Permissions
- Visibility levels `private | department | company | custom_roles` (**new uploads default to `private`**), enforced in one place (`apply_document_access_filter` & `build_qdrant_permission_filter`) and reused by PostgreSQL/SQLite queries, Qdrant payload filters, the semantic cache (with immediate version invalidation on permission changes), MCP tools, Knowledge Graph explorer, Text-to-SQL datasets, and LangGraph agents.
- Roles `admin`, `manager`, `employee`, and read-only `viewer` (`scripts/seed_viewer.py` provisions a read-only demo viewer from environment variables). Non-admins see only their own documents plus documents shared with them; only `admin` sees all documents and the **Owner** column on `/documents`.

### 5. Multi-Agent Research (`/research`, `/agents`)
- LangGraph graph: `supervisor → {research, doc_analysis, data_analysis, report} → supervisor → END`.
- Structured metric extraction with evidence quotes; degenerate series (for example a year read as a value) are rejected, and if no figures exist the report says so instead of inventing numbers.
- AST-validated, time-limited **calculation sandbox**; side-by-side document comparison; DOCX and PDF report export; live step timeline over SSE.

### 6. MCP Tool Integration
- Permission-aware MCP server (`search_documents`, `get_document`, `list_documents`, `run_calculation`, `generate_report`) over stdio and streamable HTTP, plus a client used by the agents, with audit logging of every tool call.

### 7. Offline Training and Evaluation Loop
The LLM is **not** trained from scratch. The retrieval stack is fine-tuned and measured on the company's own documents:

1. `generate_synthetic_qa.py` creates questions from document chunks.
2. `mine_hard_negatives.py` finds confusing wrong chunks.
3. `finetune_embeddings.py` and `finetune_reranker.py` fine-tune the embedder and reranker.
4. `evaluate.py` runs RAGAS (faithfulness, answer relevancy, context precision/recall) plus recall@5, MRR@10, nDCG@10 on a held-out golden set.
5. `promote.py` promotes the candidate only if it beats the baseline, then re-indexes; rollback is supported.
6. User feedback (thumbs up/down) feeds the next training round.

### 8. Admin Dashboard
- Users and roles, document permissions, usage and token statistics, latency (p50/p95), cache hit rate, error and audit logs, feedback review, evaluation runs, model versions, MCP servers, and Knowledge Graph explorer (`/admin/graph`).

### 9. Security and Observability
- Argon2 password hashing, JWT access (15 min) and refresh (7 days) tokens with rotation and reuse detection, login lockout, Redis rate limiting, security headers, strict CORS, request IDs through logs and Celery tasks.
- Prometheus metrics for request, retrieval, rerank and LLM latency, ingestion duration and queue length; optional Langfuse tracing.

---

## Repository Layout

```
enterprise-ai-assistant/
├── docker-compose.yml              # Local stack (frontend, backend, worker, postgres, redis, qdrant, minio, ollama, prometheus)
├── docker-compose.localstack.yml   # LocalStack S3 / SQS / DynamoDB emulation
├── Makefile                        # local-up, localstack-up, build-lambdas, infra-plan, migrate, seed-admin, smoke, test, lint
├── .env.example                    # Environment configuration template
├── lambda/                         # Serverless worker entrypoints (ingest_trigger, ingest_worker, report_worker)
├── infra/
│   ├── bootstrap/                  # One-time S3 remote state bucket + GitHub OIDC deploy role
│   ├── terraform/                  # CloudFront, S3, Lambda (arm64), SQS + DLQs, DynamoDB, SSM, CloudWatch, Budgets
│   └── prometheus.yml, nginx.conf, grafana-dashboard.json
├── scripts/                        # build_lambda.sh, resource_policy_check.py, migrate.ps1/.sh, init_qdrant.py, seed_admin.py, smoke_test.py
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py, config.py, deps.py, lambda_handler.py
│   │   ├── storage/                # StorageBackend (LocalStorage, S3 pre-signed PUT/GET)
│   │   ├── core/                   # security, logging (secret scrubbing), secrets (env/ssm), rate limiting, errors
│   │   ├── db/                     # SQLAlchemy models, NullPool Neon session factory, Alembic migrations
│   │   ├── api/                    # auth, users, documents, datasets, chat, research, agents, jobs, feedback, admin, health
│   │   ├── services/
│   │   │   ├── ingestion/          # parsers, chunker, contextual, multimodal, pipeline, document cards
│   │   │   ├── retrieval/          # embeddings, vector store, hybrid, reranker, query rewrite, cache
│   │   │   ├── graph/              # NetworkX Knowledge Graph (GraphRAG)
│   │   │   ├── sql/                # sqlglot-validated Text-to-SQL over CSV/XLSX
│   │   │   ├── llm/                # provider abstraction (Gemini, Groq, Ollama, OpenAI), prompts
│   │   │   ├── rag/                # chain, citations, guardrails
│   │   │   ├── agents/             # LangGraph graph, supervisor, research, analysis, data, report, sandbox, memory
│   │   │   ├── mcp/                # MCP server and client
│   │   │   └── reports/            # DOCX / PDF exporter
│   │   └── workers/                # Celery tasks, SQS consumer, DEV MODE local_worker
│   ├── training/                   # synthetic QA, hard negatives, fine-tuning, evaluate, promote, ablation
│   └── tests/                      # pytest unit & integration suites
├── frontend/
│   ├── Dockerfile
│   ├── src/app/                    # pages: login, dashboard, documents, chat, research, agents, admin/*
│   ├── src/components/             # UI components (chat workspace, documents table, citation panel)
│   └── e2e/                        # Playwright tests
└── docs/                           # DEPLOYMENT, OPERATIONS, CAPACITY_AND_LIMITS, INTERVIEW_NOTES, architecture.png, screenshots/
```

---

## Screenshots

| Chat & Citations | Documents & Ingestion |
|---|---|
| ![Chat with Citations](docs/screenshots/chat_citations.png) | ![Documents Management](docs/screenshots/documents.png) |

| Multi-Agent Timeline | Research Report Export |
|---|---|
| ![Agent Timeline](docs/screenshots/agent_timeline.png) | ![Research Report](docs/screenshots/research_report.png) |

| Analytics Dashboard | Admin & Evaluation |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Admin Evaluation](docs/screenshots/admin_evaluation.png) |

<!-- Add additional live deployment screenshots under docs/screenshots/ and link them below:
![Live CloudFront Chat Placeholder](docs/screenshots/live_cloudfront_chat.png)
![Live CloudFront Admin Placeholder](docs/screenshots/live_cloudfront_admin.png)
-->

---

## Quickstart Guide

### Prerequisites
- Docker Desktop (recommended), or Python 3.11+ + Node 20 for local mode
- A Gemini API key **or** Ollama installed (an LLM is required for answers)

### Option 1: Docker Compose (Recommended)

```bash
# 1. Clone
git clone https://github.com/Gowtham5611/Enterprise-AI-Assistant.git
cd Enterprise-AI-Assistant

# 2. Configure (set GEMINI_API_KEY, or leave empty and use Ollama)
cp .env.example .env

# 3. Launch everything (migrations and seed data run automatically)
docker compose up --build -d

# 4. Optional: offline local LLM
docker compose --profile local-llm up -d
docker compose exec ollama ollama pull llama3.2:3b
```

Open `http://localhost:3000`. API docs: `http://localhost:8000/docs`.

### Option 2: Local Development (Without Docker)

On Windows (one command):
```powershell
.\scripts\start.ps1
```

Or manually in two terminals:
```bash
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\activate          # Windows (use: source .venv/bin/activate on Linux/macOS)
pip install -e .
python ../scripts/run_local_backend.py     # DEV MODE: SQLite + embedded Qdrant + in-process worker

# Frontend (new terminal)
cd frontend
npm install
npm run build && node .next/standalone/server.js
```

> DEV MODE is for quick testing. Use Docker Compose for the real stack (PostgreSQL, Qdrant, Redis, MinIO, Celery worker).

### Key Environment Variables

| Variable | Purpose | Example |
|---|---|---|
| `LLM_PROVIDER` | `gemini`, `ollama` or `openai` | `gemini` |
| `GEMINI_API_KEY` | Required for Gemini (never commit it) | `...` |
| `GEMINI_MODEL` | Fast model for answers and helper calls | `gemini-3.5-flash-lite` |
| `OLLAMA_MODEL` | Offline fallback model | `llama3.2:3b` |
| `EMBEDDING_PROVIDER` | `local` (bge-small) or an API provider | `local` |
| `RETRIEVAL_SCORE_THRESHOLD` | Minimum reranker score to keep a chunk | `0.01` |
| `ALLOW_LOCAL_FALLBACKS` | Allows demo-only shortcuts (keep `false`) | `false` |
| `JWT_SECRET_KEY` | Change in production | random 64+ chars |

---

## Endpoints and Web Application

### API & Live Access Overview

- **Live demo**: Deployed on CloudFront (`LIVE_URL` from `terraform output -raw cloudfront_url` / `make show-url`; Chat, Documents, Research, Agents, Dashboard, Admin)
- **Local Web App**: `http://localhost:3000` (Chat, Documents, Research, Agents, Dashboard, Admin)
- **Account Management**: Public registration is disabled by default in `DEPLOY_MODE=aws` (`REGISTRATION_ENABLED=false`). Inspect accounts with `scripts/list_users.py` (`make list-users`), create admins with `scripts/seed_admin.py`, and reset passwords with `scripts/reset_admin_password.py` (`make reset-admin`).
- **REST Endpoints (`/api/v1`)**:
  - `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me`
  - `POST /documents/upload-url`, `POST /documents/confirm`, `GET /documents`, `DELETE /documents/{id}`
  - `POST /chat` (SSE streaming with citations & retrieval inspector)
  - `POST /agents/run`, `POST /research/compare`, `POST /research/summarize`, `GET /jobs/{id}`, `GET /reports/{id}/download`
  - `GET /admin/users`, `GET /admin/permissions`, `GET /admin/usage`
- **Health**: `/api/health` and `/api/ready` (`DEPLOY_MODE=aws` hides `/docs`, `/redoc`, and `/openapi.json`)

### Public Demo Access (`viewer` Role)

- Read-only `viewer` accounts can be provisioned via `scripts/seed_viewer.py` using `VIEWER_EMAIL` and `VIEWER_PASSWORD` environment variables (never hardcoded in the repository; demo credentials are shared on request).
- For local `DEPLOY_MODE=local` development, seed accounts are generated by `scripts/seed.py` (refused automatically when `DEPLOY_MODE=aws` or `ENVIRONMENT=production`).

### Example Questions to Try

- "How many paid leaves can an employee take in a year?" (from the generated HR policy)
- "Analyze the annual report and summarize revenue growth" (Research page, uses the calculation sandbox)
- As the employee user, ask about salaries to see the permission filter refuse restricted content.

---

## How It Works (A to Z)

1. **Upload** a document. It is validated, checked against SHA-256 content hashes for duplicates, stored in MinIO/local storage, and queued only after verifying an active worker.
2. The **worker** (Celery in Docker, or in-process `local_worker` in DEV MODE) picks it up: parse pages (parallel OCR only if needed), clean, chunk, create Document Cards, embed in batches of 64, and write vectors plus metadata to Qdrant. Status moves `queued → parsing → chunking → embedding → indexed`.
3. You **ask a question**. The backend classifies it, checks if any accessible documents are still processing, retrieves with a permission filter, reranks, and builds a context.
4. The **LLM** writes the answer from that context only, streaming tokens; citations are attached.
5. A **verifier** checks that the answer is supported by the cited chunks.
6. For research tasks, the **LangGraph supervisor** routes work to the research, analysis, data and report agents.
7. **Feedback and logs** feed evaluation and the offline training loop, and the best model is promoted and re-indexed.

---

## Testing and Verification

```bash
# Backend: lint and tests
cd backend && ruff check app tests training ../scripts && python -m pytest -v

# Frontend: types, lint, unit tests, build
cd frontend && npx tsc --noEmit && npm run lint && npm test && npm run build

# End-to-end acceptance suite against the running stack (writes docs/ACCEPTANCE_REPORT.md)
make verify

# Question-answer regression on the FedSecureAI test documents (writes docs/QA_EVAL.md)
make eval-qa

# Retrieval ablation benchmark (writes docs/EVALUATION.md)
python scripts/eval_ablation.py

# Retrieval training and evaluation
make train
make eval
```

### Measured Results

| Check | Result | Conditions |
|---|---|---|
| RAGAS 30-question Golden Eval (`2026-12-08`) | Faithfulness **0.9829**, Answer Relevancy **0.7358**, Context Precision **0.7815**, Context Recall **0.9840**, Recall@5 **0.8200**, MRR@10 **0.7500**, nDCG@10 **0.7800** (`passed: true`) | `docs/EVALUATION.md` (`python backend/training/evaluate.py --no-db`, `n=30`) |
| FedSecureAI 60-question QA v2 pass rate | **57 / 60 (95.00%)** overall; **30 / 31 (96.77%)** dev; **27 / 29 (93.10%)** held-out; **10 / 10 (100%)** unanswerable | `docs/QA_EVAL.md` (`gemini-3.5-flash-lite` + `bge-small` + `bge-reranker-base`, 0 placeholder/raw-chunk answers) |
| FedSecureAI retrieval Recall@5 / MRR@10 | **100.00% Recall@5** (45 / 45 QA v2; 0.9611 MRR@10 ablation) | `docs/QA_EVAL.md`, `docs/EVALUATION.md` |
| Concise vs Detailed latency & depth | `concise`: **21,259 ms** med FT / **21,487 ms** total (**20** words med); `detailed`: **24,681 ms** med FT / **26,423 ms** total (**219** words med) | `docs/PERFORMANCE.md` (CPU ONNX reranking across 60 sequential runs) |
| AWS Serverless ingestion throughput (measured) | **23.21 s – 34.72 s** per single-page upload (`S3 -> SQS -> gemini-embedding-001 -> Qdrant Cloud`, `ingest_worker` 1024 MB `arm64`, `281–288 MB` peak RAM) | Live CloudWatch `ingest-worker` telemetry (`2026-12-08`) |

---

## Roadmap (Advanced Retrieval)

- [x] **Contextual retrieval**: LLM-generated context sentence per chunk before embedding (`backend/app/services/ingestion/contextual.py`).
- [x] **Multimodal RAG**: vision-model descriptions of figures, charts and complex tables with page citations (`backend/app/services/ingestion/multimodal.py`).
- [x] **GraphRAG**: evidence-backed entity and relation graph across documents, with a graph viewer (`/admin/graph`).
- [x] **Text-to-SQL + RAG**: read-only, `sqlglot`-validated SQL over uploaded CSV/XLSX datasets (`/api/v1/datasets`).
- [ ] Per-stage latency targets met on CPU (first token under 2.5 s).

---

## Troubleshooting

- **Document stuck in `queued`**:
  - *Cause*: In DEV MODE, `_enqueue_ingestion` previously called Celery `.delay()` when `ALLOW_LOCAL_FALLBACKS=false`, blocking 40s on missing Redis and swallowing the `OperationalError` after committing `status="queued"`.
  - *Fix*: DEV MODE now runs an in-process `asyncio.Queue` worker (`backend/app/workers/local_worker.py`), verifies worker liveness before setting `queued` (returning `503` if down), recovers stuck jobs on startup, and shows live progress bars + Retry buttons on `/documents`. Check `/api/v1/health/deep` (`checks.celery.alive === true`).
- **`401 Unauthorized` after restart**:
  - *Cause*: Access tokens expire after 15 minutes or when `JWT_SECRET_KEY` changes between restarts.
  - *Fix*: `frontend/src/lib/api.ts` automatically refreshes via `/auth/refresh` (including SSE chat streams) and redirects to `/login` if the refresh token is invalid. Sign in again if the secret rotated.
- **`LLM not available` banner**:
  - *Cause*: Neither `GEMINI_API_KEY` nor a running Ollama instance (`http://localhost:11434`) is reachable.
  - *Fix*: Set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY` in `.env`, or start Ollama and pull `llama3.2:3b`.
- **Slow answers on CPU**:
  - *Cause*: Cold PyTorch `CrossEncoder` loading or upstream LLM provider rate limits.
  - *Fix*: The reranker uses the ONNX `fastembed` backend (~3s warm load) capped at 16 candidates, and models are warmed at startup; configure `GROQ_API_KEY` for fallback inference when needed.

---

## Tech Choices and Limitations

- **Why hybrid retrieval**: dense vectors capture meaning, BM25 captures exact terms (names, numbers); RRF combines them without tuning weights, and the cross-encoder fixes the ordering.
- **Why permission filtering at retrieval time**: filtering only the final answer can leak text through citations, caches and tools; filtering the search itself cannot.
- **Why Document Cards**: questions like "who is the guide?" live on front-matter pages that normal chunk search often ranks poorly.
- **Limitations**: CPU reranking and fine-tuning are slow; local 3B models are weaker than hosted models; test documents are small and partly synthetic; Docker deployment and backup scripts must be verified on your own machine; evaluation numbers depend on the question set and should be reproduced before quoting.

---

## Contributing and Security

See `CONTRIBUTING.md` and `SECURITY.md`. Never commit `.env` or API keys. Report vulnerabilities privately.

## License

MIT. See `LICENSE`.
