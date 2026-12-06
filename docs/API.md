# API Reference

All API endpoints are versioned under `/api/v1` and documented interactively at `/docs` (Swagger UI) and `/redoc`.

## Health & Observability
- `GET /health` — PostgreSQL and Redis readiness check.
- `GET /metrics` — Prometheus metrics exposition.

## Authentication (`/api/v1/auth`)
- `POST /register` — Register a new employee account.
- `POST /login` — Authenticate and receive JWT access (15m) + refresh (7d) tokens.
- `POST /refresh` — Rotate refresh token and issue new token pair.
- `POST /logout` — Revoke refresh token JTI in Redis.
- `GET /me` — Current user profile.

## Documents (`/api/v1/documents`)
- `POST /upload` — Multi-file upload to MinIO + Celery ingestion queue.
- `GET /` — Permission-filtered, paginated document list (`status`, `folder`, `tag`, `search`).
- `GET /{id}` — Document metadata.
- `PATCH /{id}` — Update visibility (`private|department|company|custom_roles`), tags, folder, or explicit roles.
- `DELETE /{id}` — Delete from MinIO, Qdrant, and PostgreSQL.
- `POST /{id}/reprocess` — Re-queue ingestion.
- `GET /{id}/download` — Download original file.
- `GET /{id}/pages` — Extracted page-by-page preview text.

## Chat & Feedback (`/api/v1/chat`, `/api/v1/feedback`)
- `POST /chat` — SSE stream (`token`, `citations`, `done`, `error`).
- `GET /chat/conversations` — List user conversations.
- `GET /chat/conversations/{id}` — Messages and citations.
- `PATCH /chat/conversations/{id}` — Rename conversation.
- `DELETE /chat/conversations/{id}` — Delete conversation.
- `GET /chat/conversations/{id}/export` — Export Markdown transcript.
- `POST /feedback` — Submit `up` / `down` rating and comment.

## Multi-Agent Research (`/api/v1/agents`, `/api/v1/research`, `/api/v1/reports`)
- `POST /agents/run` — Run LangGraph multi-agent workflow (JSON or SSE).
- `GET /agents/runs` — List agent runs.
- `GET /agents/runs/{id}` — Inspect step trace, code, and sources.
- `POST /research/compare`, `/research/summarize`, `/research/report` — Targeted research actions.
- `GET /reports/{id}/download?format=docx|pdf` — Export report.

## Administration (`/api/v1/admin`, `admin` role required except `/overview`)
- `GET /admin/overview` — Dashboard summary.
- `GET/PATCH /admin/users` — User directory & role/status management.
- `GET /admin/permissions` — Document permissions overview.
- `GET /admin/usage` — Queries, tokens, latency p50/p95, cache hit rate, unanswered questions.
- `GET /admin/errors`, `/admin/audit-logs`, `/admin/feedback` — Operational & audit views.
- `GET/POST /admin/evals`, `/admin/models` — RAGAS evaluation, training trigger, model promotion/rollback.
- `GET/POST /admin/mcp/servers`, `/admin/mcp/logs`, `/admin/mcp/test` — MCP diagnostics.
- `GET/PATCH /admin/settings` — Runtime PII masking toggle.
