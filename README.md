<div align="center">

<img src="frontend/public/favicon.svg" alt="Enterprise AI Knowledge & Research Assistant Logo" width="52" height="52" />

# Enterprise AI Knowledge & Research Assistant

**Permission-aware RAG, Multi-Agent Research, and Serverless Cloud Knowledge Platform**

[![CI](https://github.com/Gowtham5611/Enterprise-AI-Assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/Gowtham5611/Enterprise-AI-Assistant/actions/workflows/ci.yml)
[![Live Demo](https://img.shields.io/badge/Live_Demo-CloudFront_HTTPS-1D4ED8?logo=amazoncloudfront&logoColor=white)](https://d1rtsw1l7oxz13.cloudfront.net)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.11x-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-14-000000?logo=nextdotjs&logoColor=white)
![AWS Serverless](https://img.shields.io/badge/AWS-Serverless_Lambda-FF9900?logo=amazonaws&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

**[Launch Live Demo](https://d1rtsw1l7oxz13.cloudfront.net)** &nbsp;·&nbsp; [Architecture](#system-architecture) &nbsp;·&nbsp; [Screenshots](#screenshots) &nbsp;·&nbsp; [Deployment Guide](docs/DEPLOYMENT.md) &nbsp;·&nbsp; [UI Audit](docs/UI_AUDIT.md)

</div>

---

Enterprise AI Knowledge & Research Assistant enables teams to **upload internal documents and images (PDF, DOCX, PPTX, XLSX, CSV, TXT, MD, PNG, JPG, WEBP) and ask questions through a citation-backed multimodal chat and multi-agent research workspace**. Answers are grounded in retrieved text, OCR scans, extracted charts/tables, and QR codes with visual bounding-box citations and retrieval-time RBAC isolation. The platform runs identically on local Docker Compose (`DEPLOY_MODE=local`) and event-driven AWS Serverless infrastructure (`DEPLOY_MODE=aws`).

## Try It

- **[Live Demo](https://d1rtsw1l7oxz13.cloudfront.net)** — served over Amazon CloudFront HTTPS (`GET /api/ready` verified).
- **Approval-based access**: In AWS deployment (`DEPLOY_MODE=aws`), self-registration runs in `REGISTRATION_MODE=approval` by default (`pending` accounts require administrator approval in `/admin/users`, and per-user quotas protect shared model rate limits). Administrators can also pre-provision accounts or use CLI helpers (`scripts/seed_admin.py`, `scripts/seed_viewer.py`, `scripts/list_users.py`).
- **Demo access**: Read-only `viewer` credentials are never committed to the repository and are shared on request via the [Connect](#connect) links at the bottom of this page. Local seed accounts (`scripts/seed.py`) apply exclusively to `DEPLOY_MODE=local` and are automatically refused in AWS mode.

---

## Screenshots

| Grounded Chat & Page Citations (Light) | Document Ingestion & Scoping (Light) |
|---|---|
| ![Chat with Citations](docs/screenshots/chat_citations.png) | ![Documents Management](docs/screenshots/documents.png) |

| Executive Dashboard & Telemetry (Dark) | Multi-Agent Supervisor Timeline (Dark) |
|---|---|
| ![Dashboard Dark Mode](docs/screenshots/dashboard.png) | ![Agent Timeline Dark Mode](docs/screenshots/agent_timeline.png) |

| Cross-Document Research Studio (Light) | Invitation Sign-In & Live Status Footer (Light) |
|---|---|
| ![Research Comparison](docs/screenshots/research_report.png) | ![Login Light Mode](docs/screenshots/login_light.png) |

---

## System Architecture

![Enterprise AI Serverless Architecture](docs/architecture.png)

Four color-coded flows trace the platform end to end:

1. **Edge UI & Static Hosting (Blue)**: Users access the Next.js 14 static SPA over a single Amazon CloudFront HTTPS endpoint (`*.cloudfront.net` or optional `CUSTOM_DOMAIN` + ACM TLS 1.2). CloudFront attaches HSTS / `X-Frame-Options` / `Referrer-Policy` headers, rewrites SPA routes (`/chat/*`, `/agents/*`, `/admin`), and fetches static assets from private S3 `site/` via Origin Access Control (OAC).
2. **Pre-signed Upload & Resumable Ingestion (Amber / Pink)**: Files upload directly from the browser to S3 `uploads/` via short-lived pre-signed `PUT` URLs. S3 object events invoke `ingest_trigger` (128 MB) to validate extension/size and enqueue an SQS message. `ingest_worker` (1024 MB, 300s) parses documents, strips repeated headers, coordinates batches under a shared DynamoDB `EmbeddingRateLimiter` (`24,000 TPM` budget with a `3,000 TPM` chat query reserve), upserts deterministic `uuid5` Qdrant points incrementally, and schedules `60s` SQS continuation messages if remaining Lambda time drops below the safety margin.
3. **Permission-Filtered RAG Chat (Purple)**: CloudFront proxies `/api/*` directly to the FastAPI + Mangum `API` Lambda Function URL (`60s` timeout). Requests authenticate via JWT, enforce DynamoDB fixed-window rate limits, run dense + sparse BM25 retrieval in Qdrant with owner/department/role payload filters, and stream cited answers over SSE.
4. **Async Multi-Agent Reports & Observability (Teal / Slate)**: Long-running `/agents/run` and `/research/*` tasks enqueue messages to the SQS `report` queue and return a job ID immediately for UI polling. `report_worker` (1024 MB, 900s) executes the LangGraph supervisor graph (`research`, `analysis`, `data`, `report`), exports PDF/DOCX artifacts to S3 `reports/`, and updates DynamoDB job state while CloudWatch alarms and SSM `SecureString` parameters govern runtime operations.

---

## Tech Stack

| Layer | Local / Docker (`DEPLOY_MODE=local`) | AWS Serverless (`DEPLOY_MODE=aws`) | Responsibilities |
|---|---|---|---|
| **Frontend & Design System** | Next.js 14 standalone (`localhost:3000`) | Static export on **S3** behind **CloudFront** (OAC) | Tailwind + token-driven UI primitives, self-hosted `Inter` & `JetBrains Mono` (`next/font`), Light/Dark themes, `Ctrl/Cmd+K` command palette |
| **API Runtime** | FastAPI (`uvicorn`, port 8000) | **AWS Lambda** (`arm64`, Mangum) + Function URL | JWT auth with refresh rotation, RBAC, pre-signed URLs, hybrid RAG, MCP tools |
| **Async Workers** | Celery + Redis (or `local_worker`) | **S3 Events -> SQS (+ DLQ) -> Lambda** (`ingest_worker`, `report_worker`) | Parsing, OCR fallback, chunking, SHA-256 deduplication, resumable batch embeddings, report synthesis |
| **Relational DB** | PostgreSQL 16 (SQLite in DEV MODE) | Managed Postgres (**Neon** with `NullPool` + TLS) | Users, document metadata, permissions, conversations, audit logs, feedback |
| **Vector Store** | Qdrant (`localhost:6333` or embedded) | **Qdrant Cloud** (`enterprise_chunks`, 768 dims) | Dense + sparse BM25 vectors with retrieval-time permission payload filters |
| **Cache / State** | Redis 7 (`FakeRedis` in DEV MODE) | **DynamoDB** TTL tables (`jobs`, `cache`, `ratelimit`) | Async job tracking, permission-scoped cache, rate limits, embedding TPM reservations |
| **Object Storage** | MinIO (`localhost:9000` or `.local_storage`) | Private encrypted **Amazon S3** (`site/`, `uploads/`, `reports/`) | Static web assets, pre-signed direct uploads, generated DOCX/PDF reports |
| **Secrets & IaC** | `.env` environment variables | **AWS SSM** (`SecureString`) + **Terraform** (`infra/terraform`) | Runtime secrets, GitHub OIDC deployment, `scripts/resource_policy_check.py` enforcement |

---

## Key Features & Engineering Highlights

### 1. Enterprise UI, Accessibility & Session Hardening (`/login`, `/dashboard`, `*`)
- **Design System & Primitives**: Token-driven light/dark themes ([docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md)), reusable `Button`, `Input`, `Select`, `Table`, `Dialog`/`Drawer`, `DropdownMenu`, `StatusChip`, `Toast`, `Skeleton`, and `CommandPalette` (`Ctrl/Cmd+K`) built with `lucide-react` and zero external runtime font/image requests.
- **Accessibility & Responsive Quality**: `0` serious/critical `@axe-core/playwright` violations across all 12 audited routes, `100 / 100 / 100 / 100` Lighthouse on `/login` (desktop and mobile), and zero horizontal overflow across 19 routes at `1440px`, `834px`, and `390px` ([docs/UI_AUDIT.md](docs/UI_AUDIT.md)).
- **Session Isolation & Global Connect Footer**: Tokens reside strictly in `sessionStorage` (no cross-tab/cross-session auto-login, empty credential inputs on load, automatic `?next=` redirect, query-cache purge on sign-out, and configurable inactivity expiry via `NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES`). Every route displays a footer with Connect links, release tag, and live `/api/ready` health pill.

### 2. Multimodal RAG Chat (`/chat`)
- Server-sent events (SSE) streaming with Markdown/table rendering, CSV export (`AI-extracted, please verify`), verification badges (`Verified` / `Partially verified` / `Unverified`), and `"Documents only"` vs `"Documents + general knowledge"` answer modes.
- Supports up to 3 image attachments per message (drag, paste, file picker, or `"Add to knowledge base"`), a browser QR scanner (`Scan QR`), and clickable citation chips opening rendered page visuals with highlighted bounding boxes and `"Share QR"` links.
- **Retrieval Inspector** exposes retrieved chunks, reranker scores, and per-stage timings, plus strict refusal callouts when evidence is absent.

### 3. Resumable Multimodal Document Ingestion (`/documents`)
- Direct S3 pre-signed upload with magic-byte validation, EXIF/GPS stripping, SHA-256 deduplication, PyMuPDF + scanned-page vision OCR + chart/table extraction, offline QR decoding (`zxing-cpp`), and per-document vision caps (`MAX_VISION_ITEMS_PER_DOC`).
- Coordinates large multi-page PDF and vision batches via DynamoDB `ProviderRateLimiter` (`24k TPM` embedding / `8 RPM` vision budgets), `RetryInfo.retryDelay` parsing, incremental Qdrant `uuid5` persistence, `60s` SQS continuations, and clean human-readable UI status/Retry controls.

### 4. Role-Based Permissions, Multi-Agent Research & MCP
- Visibility levels (`private`, `department`, `company`, `custom_roles`) enforced identically across SQL, Qdrant payload filters, caches, Text-to-SQL (`sqlglot`), Knowledge Graph (`/admin/graph`), and LangGraph agents (`supervisor -> research / doc_analysis / data_analysis / report`).
- Permission-aware MCP server (`search_documents`, `get_document`, `list_documents`, `run_calculation`, `generate_report`) and full admin console (`/admin/users`, `/admin/permissions`, `/admin/usage`, `/admin/evaluation`, `/admin/errors`, `/admin/feedback`).

---

## Quick Start

### Option 1: Docker Compose (Local Full Stack)

```bash
git clone https://github.com/Gowtham5611/Enterprise-AI-Assistant.git
cd Enterprise-AI-Assistant
cp .env.example .env           # set GEMINI_API_KEY (or use Ollama profile)
docker compose up --build -d
```

Open `http://localhost:3000` (API docs at `http://localhost:8000/docs`).

### Option 2: Local Python + Node (Without Docker)

```powershell
# Windows one-command launcher (SQLite + embedded Qdrant + local worker)
.\scripts\start.ps1
```

Or run manually:

```bash
# Backend
cd backend && python -m venv .venv && pip install -e .
python ../scripts/run_local_backend.py

# Frontend
cd frontend && npm install && npm run build && node .next/standalone/server.js
```

> Local seed accounts (`scripts/seed.py`) work only in `DEPLOY_MODE=local` and are refused in `DEPLOY_MODE=aws`.

### Option 3: AWS Serverless Deployment

Follow [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (`infra/bootstrap` -> SSM `SecureString` -> `scripts/migrate.ps1` -> `scripts/init_qdrant.py` -> `scripts/seed_admin.py` -> GitHub Actions `Deploy Serverless AWS` gated on `CI`).

### Documentation Index

- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — AWS Serverless runbook, session behavior, user provisioning (`list-users`, `reset-admin`), optional custom domain
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — CloudWatch alarms, SQS DLQs, rate-limit budgets, Terraform state-lock recovery
- [docs/EVALUATION.md](docs/EVALUATION.md) — RAGAS golden evaluation & retrieval ablation benchmarks
- [docs/PERFORMANCE.md](docs/PERFORMANCE.md) — Measured end-to-end streaming latencies and worker telemetry
- [docs/UI_AUDIT.md](docs/UI_AUDIT.md) & [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) — Before/after UI audit scores, Lighthouse/axe metrics, tokens & primitives
- [docs/CAPACITY_AND_LIMITS.md](docs/CAPACITY_AND_LIMITS.md) & [docs/CHANGELOG.md](docs/CHANGELOG.md) — Quotas, worker limits, and release history

---

## Testing & Verification

```bash
# Backend lint & test suite (89 tests)
cd backend && ruff check app tests training ../scripts ../lambda && python -m pytest -q

# Frontend types, lint, unit tests, static export build
cd frontend && npx tsc --noEmit && npm run lint && npm test && NEXT_OUTPUT=export npm run build

# Repository hygiene, Terraform & IAM checks
python scripts/audit_repo.py && python scripts/resource_policy_check.py infra/terraform

# Extended live verification against deployed CloudFront URL
python scripts/live_verify.py --base-url https://d1rtsw1l7oxz13.cloudfront.net
```

### Measured Results

| Area | Measured Result | Source & Conditions |
|---|---|---|
| **RAGAS Golden Eval (`2026-12-08`)** | Faithfulness **0.9829**, Answer Relevancy **0.7358**, Context Precision **0.7815**, Context Recall **0.9840**, Recall@5 **0.8200**, MRR@10 **0.7500**, nDCG@10 **0.7800** | [docs/EVALUATION.md](docs/EVALUATION.md) (`n=30`, `passed: true`) |
| **QA v2 Accuracy** | **57 / 60 (95.00%)** overall; **30 / 31 (96.77%)** dev; **27 / 29 (93.10%)** held-out; **10 / 10 (100%)** unanswerable | [docs/QA_EVAL.md](docs/QA_EVAL.md) (`gemini-3.5-flash-lite` + `bge-small` + `bge-reranker-base`) |
| **Retrieval Ablation** | **100.00% Recall@5** (45 / 45 QA v2; **0.9611 MRR@10** ablation) | [docs/EVALUATION.md](docs/EVALUATION.md), [docs/QA_EVAL.md](docs/QA_EVAL.md) |
| **Chat Latency (CPU Reranking)** | **22,539 ms** median first token (`29,057 ms` p95); `concise`: **21,259 ms** FT / **21,487 ms** total; `detailed`: **24,681 ms** FT / **26,423 ms** total | [docs/PERFORMANCE.md](docs/PERFORMANCE.md) (60 sequential runs with CPU ONNX `BAAI/bge-reranker-base`) |
| **Serverless Ingest Telemetry** | **23.21 s – 34.72 s** per single-page S3 upload (`281–288 MB` peak RAM on `arm64` 1024 MB worker) | CloudWatch `ingest-worker` telemetry (`2026-12-08`) |
| **Frontend Quality & A11y (`v1.0.14`)** | Lighthouse `/login`: **100 / 100 / 100 / 100** (desktop & mobile); `@axe-core/playwright`: **0 serious/critical** across 12 routes; **0** horizontal overflows across 19 routes (`390px–1440px`) | [docs/UI_AUDIT.md](docs/UI_AUDIT.md) |

---

## Roadmap

- [x] **Contextual retrieval**: LLM-generated context sentence per chunk before embedding (`backend/app/services/ingestion/contextual.py`).
- [x] **Multimodal RAG**: Vision descriptions of figures, charts, and complex tables with page citations (`backend/app/services/ingestion/multimodal.py`).
- [x] **GraphRAG**: Evidence-backed entity and relation graph across documents (`/admin/graph`).
- [x] **Text-to-SQL + RAG**: Read-only, `sqlglot`-validated SQL over CSV/XLSX datasets (`/api/v1/datasets`).
- [x] **Enterprise UI & Session Hardening**: Shared design system, dark/light themes, mobile/tablet responsiveness, WCAG AA compliance, and `sessionStorage` + idle timeout isolation (`v1.0.14`).
- [ ] Sub-3s first-token target via hosted GPU cross-encoder inference (current CPU ONNX baseline measured at `22.5 s` median in [docs/PERFORMANCE.md](docs/PERFORMANCE.md)).

---

## Connect

Built by **Gowtham R** — reach out for engineering feedback or a read-only demo walkthrough:

- **GitHub**: [github.com/Gowtham5611](https://github.com/Gowtham5611)
- **LinkedIn**: [linkedin.com/in/gowtham-r-837a762a8](https://www.linkedin.com/in/gowtham-r-837a762a8/)
- **Portfolio**: [portfolio-beige-psi-e8yfm0scgi.vercel.app](https://portfolio-beige-psi-e8yfm0scgi.vercel.app/)
- **Email**: [gowthammysonrgr@gmail.com](mailto:gowthammysonrgr@gmail.com)

---

## License

MIT. See [LICENSE](LICENSE).
