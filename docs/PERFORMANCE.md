# Measured Latency & Performance Report

- **Date**: 2026-12-06 13:02 UTC
- **Command**: `backend\.venv\Scripts\python scripts\eval_qa.py`
- **Model**: `gemini-3.5-flash-lite` + `BAAI/bge-small-en-v1.5` + `BAAI/bge-reranker-base` (16 candidates)
- **Sample Size**: 20 live queries

| Metric | Median | p95 |
| --- | --- | --- |
| First Token Latency | 18878 ms | 25640 ms |
| Full Answer Latency | 19246 ms | 25828 ms |

## Document Ingestion Throughput (DEV MODE, In-Process Worker)
- **Date**: 2026-12-06
- **56-page PDF (`FINAL_REPORT.pdf`, ~3 MB)**: **17.86 s** end-to-end (`parsing` -> `chunking` -> `embedding` batch=64 -> `indexed`)
- **Small `.txt` (`inj_test_live.txt`)**: **2.22 s** end-to-end
- **Duplicate SHA-256 PDF upload**: **< 0.2 s** (re-embedding skipped)
