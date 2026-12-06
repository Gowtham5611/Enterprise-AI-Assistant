# Changelog

## v1.0.0 — 2026-12-06
- **Core Platform**: FastAPI + Next.js 14 + PostgreSQL 16 + Redis 7 + Qdrant + MinIO + Celery + Ollama/Gemini/OpenAI.
- **Security Hardening**: Production startup secret validation, magic-byte & zip-bomb upload protection, security headers middleware, login lockout, refresh-token reuse detection, JWT secret rotation, and SSE client-disconnect cancellation.
- **Retrieval & Agents**: Hybrid dense + BM25 RRF fusion, CrossEncoder reranking, citation highlight offsets, near-duplicate chunk deduplication, LangGraph multi-agent workflow with sandboxed pandas execution, DOCX/PDF exports, and permission-aware FastMCP server.
- **Evaluation & Ops**: 60-document / 128-question ablation suite, automated 10-point acceptance verification (`make verify`), production compose + Nginx SSE proxy, Prometheus + Grafana dashboard, backup/restore scripts, and complete interview/deployment documentation.
