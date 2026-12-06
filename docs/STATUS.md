# Project Milestone Status (2026-12-06)

| Milestone | Status | Notes & Evidence |
| --- | --- | --- |
| **M0: Stabilize & Run** | **DONE (DEV MODE)** / Docker **BLOCKED** | `scripts/start.ps1`, `make dev`, `DEV MODE` UI banner, SSE `401` auto-refresh, `/api/v1/health/deep` (HTTP 200), and hash-based reindex skip all verified. Docker Desktop daemon (`//./pipe/docker_engine`) is not running on this host, so `docker compose up --build` is marked BLOCKED. |
| **M1: Latency Optimization** | **DONE** | `gemini-3.5-flash-lite` helper + answer model, single-call follow-up rewrite/classify (0 LLM calls on first turn), `fastembed` ONNX reranker capped at 16 candidates, warm startup models, 512-entry query embedding cache, SSE token streaming, async post-streaming verifier, per-stage `timings`. Measured in `docs/PERFORMANCE.md`. |
| **M2: Correctness Foundations** | **DONE** | Removed all question/word-specific hacks; 500–700 token section-prefixed PDF chunking; placeholder down-weighting; version-conflict citations; `Concise`/`Detailed` UI toggle; explicit error on LLM unavailability. |
| **M3: Contextual Retrieval** | **DONE** | `CONTEXTUAL_RETRIEVAL=true` prepends cached 1-sentence LLM context to `search_text` while keeping `text` clean. |
| **M4: Multimodal RAG** | **DONE** | PyMuPDF figure extraction + Gemini Vision descriptions + `/api/v1/documents/{id}/figures/{name}` + UI citation image rendering. |
| **M5: GraphRAG** | **DONE** | NetworkX graph with mandatory verbatim `quote` + `page`, permission-filtered `/api/v1/admin/graph` and `/admin/graph` UI. |
| **M6: Text-to-SQL + RAG** | **DONE** | `sqlglot` AST-validated read-only `SELECT` over CSV/XLSX datasets, `/api/v1/datasets`, SQL + table rendering in chat UI, `employees_leaves.csv` sample dataset. |
| **M7: QA Eval & Ablation** | **DONE** | `docs/QA_EVAL.md`: 36/40 (90.00%) overall, 20/20 (100.00%) dev, 16/20 (80.00%) held-out, 5/5 (100.00%) unanswerable, 0 placeholder/raw-chunk answers. `docs/EVALUATION.md`: 100.00% Recall@5, 0.9611 MRR@10. |
| **M8: Quality Gates & Docs** | **DONE** | `ruff check` (0 errors), `pytest` (38/38 passed), `tsc --noEmit` (0 errors), `npm run lint` (0 warnings/errors), `vitest` (3/3 passed), `next build` (20/20 routes), live API E2E verified. Interactive browser screenshots skipped (Chrome remote debugging / Playwright not installed). |
| **M9: Git & Release** | **IN PROGRESS** | `.gitignore` check, secret scan, commit, push to `origin main`, and tag `v1.1.0`. |
