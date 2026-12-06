# Enterprise AI Knowledge & Research Assistant — Audit & Baseline Report

**Audit Date**: 2026-12-06  
**Baseline Commands Run**:
- Backend lint: `cd backend && .\.venv\Scripts\ruff check app tests training ..\scripts` -> **Passed (0 errors)**
- Backend tests: `cd backend && .\.venv\Scripts\python -m pytest -v --cov=app --cov-report=term-missing` -> **18 passed in 24.14s, 76% total coverage**
- Frontend checks: `cd frontend && npm run typecheck && npm run lint && npm run test` -> **tsc 0 errors, eslint 0 warnings/errors, Vitest 3/3 passed**
- Docker daemon check: `docker info --format '{{.ServerVersion}}'` -> **UNAVAILABLE** (`open //./pipe/docker_engine: The system cannot find the file specified`; `C:\Program Files\Docker\Docker\Docker Desktop.exe` not found on host).

---

## 1. Original 10 Acceptance Criteria Audit

| # | Acceptance Criterion | Status | Evidence / Notes |
| :- | :--- | :--- | :--- |
| 1 | `docker compose up --build` starts every service healthy; seed runs automatically | **UNVERIFIED** | `docker-compose.yml` valid (`docker-compose config --quiet` exit 0), but Docker daemon is not running on host. |
| 2 | Uploading 5 sample files -> `indexed`; leave question returns "24 paid leaves" + citation to `HR_Policy.pdf` | **VERIFIED (Local)** | Verified in local demo (`scripts/run_local_backend.py`) + Playwright E2E (`docs/screenshots/chat_citations.png`). Docker/Celery path unverified until Docker runs. |
| 3 | Employee-role user asking about salaries gets no restricted content or citations | **VERIFIED (Unit)** | Verified in `tests/test_documents.py` and `tests/test_vector_store.py`. Needs 25-prompt adversarial suite (`scripts/verify_acceptance.py`). |
| 4 | Agent run for annual report returns computed revenue growth, code, and downloadable DOCX/PDF | **VERIFIED** | Verified in `tests/test_agents.py::test_agent_run_and_report_download` (`growth_pct == 25.0`, `%PDF`, `PK` DOCX). |
| 5 | MCP server tools callable from agent and logged in admin page | **VERIFIED (Unit)** | Verified in `tests/test_mcp_and_training.py` and `tests/test_admin.py` (`mcp_tool_logs` persisted). |
| 6 | `make train` runs full training pipeline, comparison report, `promote.py`, `reindex` | **VERIFIED (Tiny)** | Verified on tiny dataset in `tests/test_mcp_and_training.py`. Full 50+ doc corpus training run pending (N7). |
| 7 | RAGAS evaluation runs and shows metrics in admin UI | **VERIFIED (Local)** | `training/evaluate.py --no-db` ran on 30-question `golden.jsonl` (`faithfulness=0.9829`); UI verified in `docs/screenshots/admin_evaluation.png`. |
| 8 | All backend and frontend tests pass; lint passes; CI workflow valid | **VERIFIED** | `pytest` 18/18, `ruff` 0 errors, `tsc` 0 errors, `eslint` 0 errors, `vitest` 3/3. Backend service coverage is 76% (target >= 80%). |
| 9 | README explains setup (<10 cmds), architecture, features, tech choices, limitations, resume summary | **VERIFIED** | Present in `README.md`; needs update with N4–N7 measured numbers. |
| 10 | Screenshots of dashboard, documents, chat with citations, research report, agent timeline, admin evaluation | **VERIFIED** | 6 PNGs saved in `docs/screenshots/`. Need fresh light/dark/mobile screenshots after N8 polish. |

---

## 2. Hardening & Production Readiness Checklist

| Area | Status | Gap / Finding |
| :--- | :--- | :--- |
| Startup env & secret validation | **FAILED** | `config.py` allows default `JWT_SECRET_KEY` and `minioadmin` in `production` mode. |
| Deep health check (`/api/v1/health/deep`) | **FAILED** | Only `/health` (DB + Redis) exists; no Qdrant, MinIO, Celery, embedding, reranker, LLM checks. |
| Production compose + Nginx reverse proxy | **FAILED** | Missing `docker-compose.prod.yml` and `infra/nginx.conf` (port 80, SSE buffering off). |
| Ollama auto-pull + UI banner | **FAILED** | No auto-pull entrypoint for `ollama` or UI downloading banner. |
| Magic-byte validation & zip-bomb protection | **FAILED** | `documents.py` checks extension only; no magic-byte or ZIP decompression ratio checks. |
| SSE server-side cancellation | **FAILED** | `chain.py` and `graph.py` do not abort generation on client disconnect (`request.is_disconnected()`). |
| Security headers, lockout, token reuse detection | **FAILED** | Missing security headers middleware, login lockout, refresh token reuse revocation, secret rotation. |
| Citation highlight offsets & chunk dedup | **FAILED** | No character offsets for UI highlighting or near-duplicate chunk deduplication; chat export lacks PDF. |
| Cost & monthly usage limits | **FAILED** | No per-user/model cost tracking or monthly token/cost cap enforcement. |
| Scale evaluation (50+ docs, 120+ golden Qs, ablation) | **FAILED** | Currently 5 docs and 30 questions; no ablation report (`docs/EVALUATION.md`). |
| Observability & ops (Grafana, backup/restore, RUNBOOK) | **FAILED** | Prometheus exists; missing Grafana dashboard, `backup.sh`/`restore.sh`, `docs/RUNBOOK.md`. |
| CI/CD, security/release docs, Interview Kit | **FAILED** | Missing `pip-audit`/`npm audit` in CI, `DEPLOYMENT.md`, `INTERVIEW_GUIDE.md`, `RESUME.md`, `LICENSE`, `SECURITY.md`. |

---

## 3. Ranked Defects & Remediation Plan

1. **[HIGH]** Default secrets allowed in production (`app/config.py`) -> Add startup validator refusing default secrets when `ENVIRONMENT == "production"`.
2. **[HIGH]** Upload validation relies only on file extension (`app/api/documents.py`) -> Add magic-byte verification and ZIP bomb guard (`MAX_UNCOMPRESSED_BYTES`, compression ratio check).
3. **[HIGH]** Missing security headers, login lockout, and refresh-token reuse detection (`app/core/security.py`, `app/api/auth.py`, `app/main.py`) -> Implement middleware + Redis lockout + family/JTI reuse detection + rotation key support.
4. **[HIGH]** SSE streams continue generating after client disconnects (`app/services/rag/chain.py`, `app/services/agents/graph.py`) -> Pass `request.is_disconnected` check into generators.
5. **[MEDIUM]** Backend coverage is 76% (target >= 80%) -> Add tests for ingestion pipeline, LLM providers, security hardening, and cancellation.
6. **[MEDIUM]** Missing `/api/v1/health/deep`, `docker-compose.prod.yml`, `infra/nginx.conf`, Ollama auto-pull -> Implement in N2.
7. **[MEDIUM]** Small evaluation corpus (5 docs, 30 Qs) -> Expand to 50+ docs, 120+ golden Qs, and run full ablation & training loop (N6–N7).
8. **[LOW]** Missing operational scripts, Grafana dashboard, and interview/release docs -> Implement in N9–N11.
