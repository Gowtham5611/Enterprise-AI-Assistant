# Performance & Load Test Report

**Run Date**: 2026-12-06 04:49 UTC
**Hardware / OS**: Windows-11-10.0.26200-SP0 (16 logical CPUs)
**Target**: Local FastAPI (`uvicorn` 1 worker, SQLite + FakeRedis + Qdrant `:memory:` + `LLM_PROVIDER=mock`)
**Command**: `backend/.venv/Scripts/python scripts/load_test.py`

| Endpoint | Requests | Concurrency | p50 Latency (ms) | p95 Latency (ms) | Throughput (req/s) | Error Rate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `GET /health` | 60 | 10 | 51.48 | 100.35 | 170.43 | 0.0 |
| `POST /api/v1/chat` (SSE, cached+RAG) | 30 | 5 | 286.82 | 1428.77 | 11.89 | 0.0 |
