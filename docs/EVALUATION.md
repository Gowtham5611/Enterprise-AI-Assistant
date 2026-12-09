# Retrieval & Feature Ablation Evaluation

- **Date**: 2026-12-06 13:14 UTC
- **Command**: `backend\.venv\Scripts\python scripts\eval_ablation.py`
- **Corpus**: 3 FedSecureAI PDFs, 30 answerable document questions (`qa_fedsecureai.jsonl`)

| Configuration | Indexed Chunks | Recall@5 | MRR@10 | Median Retrieval+Rerank Latency |
| --- | ---: | ---: | ---: | ---: |
| `baseline_hybrid` | 96 | 100.00% | 0.9611 | 12227.7ms |
| `+contextual` | 96 | 100.00% | 0.9611 | 9967.3ms |
| `+contextual+multimodal` | 108 | 100.00% | 0.9611 | 9861.1ms |
| `+contextual+multimodal+graph` | 108 | 100.00% | 0.9611 | 7871.2ms |

---

## RAGAS Golden Dataset Evaluation (Latest Run)

- **Date**: 2026-12-08 UTC
- **Command**: `python backend/training/evaluate.py --no-db` (executed locally against the generated 30-sample `golden.jsonl` benchmark)
- **Sample Size**: `30`
- **Gate Result**: **PASSED** (`passed: true`)

| Metric | Score |
| --- | ---: |
| Faithfulness | **0.9829** |
| Answer Relevancy | **0.7358** |
| Context Precision | **0.7815** |
| Context Recall | **0.9840** |
| Retrieval Recall@5 | **0.8200** |
| Retrieval MRR@10 | **0.7500** |
| Retrieval nDCG@10 | **0.7800** |
