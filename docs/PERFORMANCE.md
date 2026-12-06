# Measured Latency & Performance Report

- **Date**: 2026-12-06 13:02 UTC
- **Command**: `backend\.venv\Scripts\python scripts\eval_qa.py`
- **Model**: `gemini-3.5-flash-lite` + `BAAI/bge-small-en-v1.5` + `BAAI/bge-reranker-base` (16 candidates)
- **Sample Size**: 20 live queries

| Metric | Median | p95 |
| --- | --- | --- |
| First Token Latency | 18878 ms | 25640 ms |
| Full Answer Latency | 19246 ms | 25828 ms |
