# Resume & Demo Kit

## Two-Line Project Summary
Built an end-to-end **Enterprise AI Knowledge & Research Assistant** (FastAPI, Next.js 14, PostgreSQL 16, Qdrant, Redis, MinIO, Celery, LangGraph, MCP) with permission-filtered hybrid dense+BM25 retrieval, cross-encoder reranking, an AST-sandboxed data-analysis agent, and an automated retrieval fine-tuning + RAGAS evaluation loop.

## Resume Bullets (Strictly Grounded in Measured Results)
- Architected a local-first enterprise RAG platform (FastAPI, Next.js 14, Qdrant, Celery, MinIO) with hybrid dense + BM25 RRF fusion and CrossEncoder reranking, improving **Recall@5 from 0.8438 (dense) to 1.0000** and **nDCG@10 from 0.8396 to 0.9704** across a 60-document, 117-question ablation suite (`docs/EVALUATION.md`).
- Enforced zero-trust document RBAC (`private | department | company | custom_roles`) across PostgreSQL, Qdrant payload filters, Redis semantic cache, MCP tools, and LangGraph agents, achieving **0.0% permission leakage** across 25 adversarial prompts and cache-probing tests (`docs/ACCEPTANCE_REPORT.md`).
- Built a LangGraph multi-agent research workflow (`supervisor -> research / doc_analysis / data_analysis / report`) with an AST-validated subprocess calculation sandbox and automated DOCX/PDF report generation.
- Hardened authentication and streaming with Argon2id, login lockout, refresh-token reuse detection, zero-downtime JWT secret rotation, magic-byte/zip-bomb upload validation, and SSE client-disconnect cancellation (**27/27 backend pytest**, **3/3 Vitest**, **0 lint/type errors**).

## 2-Minute Demo Script
1. **0:00–0:25 — Login & RBAC**: Sign in as `admin@company.com`, show `/dashboard` and `/documents` with `HR_Policy.pdf` (company) and `Salary_Report.xlsx` (restricted).
2. **0:25–0:55 — Grounded Chat & Citations**: Ask *"How many paid leaves can an employee take in a year?"* on `/chat`; show SSE streaming, `[HR_Policy.pdf, 2]`, and click the citation chip to view the highlighted snippet.
3. **0:55–1:25 — Multi-Agent Research**: Open `/research`, run *"Analyze the annual report and summarize revenue growth"*, show the live step timeline, computed `25.0%` growth + Python code, and download the PDF report.
4. **1:25–2:00 — Evaluation & Ops**: Open `/admin/evaluation` and `/admin/mcp` to show RAGAS metrics, model promotion/rollback controls, and MCP tool audit logs.

## LinkedIn Post Draft
I just shipped **Enterprise AI Knowledge & Research Assistant (v1.0.0)** — an open, local-first enterprise RAG and multi-agent research platform built with FastAPI, Next.js 14, Qdrant, Celery, LangGraph, and MCP.

Highlights from our ablation & security evaluation:
- Hybrid RRF + Cross-Encoder Reranking lifted Recall@5 from 84.4% -> 100% and nDCG@10 from 0.84 -> 0.97 on a 60-document enterprise corpus.
- Zero permission leaks (0/25) across adversarial prompts & semantic-cache probing.
- AST-sandboxed Python calculation agent + DOCX/PDF report exports.
- Full CI/CD, Prometheus/Grafana monitoring, and offline retrieval fine-tuning loop.
