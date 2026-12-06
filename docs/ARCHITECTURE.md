# Architecture Overview

## System Diagram

```mermaid
flowchart LR
    U[Employee / Admin Browser] --> FE[Next.js 14 Frontend]
    FE -->|REST + SSE| BE[FastAPI Backend]
    BE -->|Auth / Metadata / Logs| PG[(PostgreSQL 16)]
    BE -->|Rate Limit / Cache / Broker| RD[(Redis 7)]
    BE -->|Raw Files| MN[(MinIO S3)]
    BE -->|Hybrid Dense + BM25 Search| QD[(Qdrant)]
    BE -->|Queue Tasks| WK[Celery Worker]
    WK --> MN
    WK --> QD
    WK --> PG
    BE -->|Default Local LLM| OL[Ollama]
    BE -->|Metrics| PR[Prometheus]
```

## Core Subsystems

1. **Ingestion Pipeline**: Multi-format parsing (PyMuPDF + pytesseract OCR, python-docx, openpyxl/pandas, TXT/MD) -> structure-aware 800-token chunking -> BGE-small dense + fastembed BM25 sparse indexing in Qdrant.
2. **Permission Enforcement**: Centralized in `backend/app/services/permissions.py` and applied to SQLAlchemy queries, Qdrant payload filters, Redis semantic cache scopes, MCP tools, and LangGraph agents.
3. **Hybrid Retrieval & Guardrails**: Multi-query expansion -> dense + BM25 RRF fusion (top 30) -> CrossEncoder reranking (top 6) -> prompt-injection stripping, optional PII masking, and post-answer faithfulness verification.
4. **Multi-Agent Research**: LangGraph `StateGraph` (`supervisor -> {research, doc_analysis, data_analysis, report} -> supervisor -> END`) with AST-validated subprocess calculation sandbox and DOCX/PDF export.
5. **MCP & Continuous Training**: Internal FastMCP server (`stdio` and `streamable-http`) + offline retrieval fine-tuning and RAGAS evaluation loop (`backend/training/`).
