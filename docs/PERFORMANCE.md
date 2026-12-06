# Measured Latency & Performance Report

- **Date**: 2026-12-06 17:15 UTC
- **Command**: `backend\.venv\Scripts\python scripts\eval_qa.py`
- **Model**: `gemini-3.5-flash-lite` + `BAAI/bge-small-en-v1.5` + `BAAI/bge-reranker-base` (16 candidates)
- **Sample Size**: 60 live queries

| Metric | Median | p95 |
| --- | --- | --- |
| First Token Latency | 22539 ms | 29057 ms |
| Full Answer Latency | 22706 ms | 29249 ms |

## Per-Mode Measured Latency
| Mode | Queries | Median First-Token | p95 First-Token | Median Total | p95 Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| `concise` | 50 | 21259 ms | 29267 ms | 21487 ms | 29384 ms |
| `detailed` | 10 | 24681 ms | 26430 ms | 26423 ms | 28718 ms |

## Document Ingestion Throughput (DEV MODE, In-Process Worker)
- **Date**: 2026-12-06
- **56-page PDF (`FINAL_REPORT_bench.pdf`, ~3 MB)**: **17.86 s** end-to-end
- **Small `.txt` (`inj_test_live.txt`)**: **2.22 s** end-to-end
- **Duplicate SHA-256 PDF upload (`FINAL_REPORT_1.pdf`)**: **< 0.2 s** (re-embedding skipped)
