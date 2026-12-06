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
