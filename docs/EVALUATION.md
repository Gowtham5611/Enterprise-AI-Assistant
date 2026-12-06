# Retrieval & RAG Ablation Evaluation

**Run Date**: 2026-12-06 04:53 UTC
**Command**: `backend/.venv/Scripts/python backend/training/run_ablation.py`
**Corpus Size**: 60 documents (63 chunks) across HR, Finance, IT, Legal, Projects
**Golden Dataset**: `backend/training/data/golden_120.jsonl` (122 questions: 96 lookup, 25 unanswerable, 1 restricted)
**Embeddings / Sparse**: `HashFallbackEmbeddingProvider(384)` + `BM25` (offline deterministic run; production Docker uses `BAAI/bge-small-en-v1.5` + `fastembed Qdrant/bm25` + `BAAI/bge-reranker-base`)

| Configuration | Recall@5 | MRR@10 | nDCG@10 | Faithfulness | Answer Relevancy | Context Precision | Context Recall | Refusal Acc | Leakage Rate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `dense_only` | 0.8438 | 0.8071 | 0.8396 | 0.955 | 0.8518 | 0.9015 | 0.9488 | 1.0 | 0.0 |
| `bm25_only` | 0.9271 | 0.8498 | 0.9097 | 0.9683 | 0.8625 | 0.9183 | 0.9654 | 1.0 | 0.0 |
| `hybrid_rrf` | 0.9792 | 0.8715 | 0.9183 | 0.9767 | 0.8679 | 0.9204 | 0.9758 | 1.0 | 0.0 |
| `hybrid_reranker` | 0.7708 | 0.7708 | 0.7708 | 0.9433 | 0.8427 | 0.885 | 0.9342 | 1.0 | 0.0 |
| `hybrid_reranker_rewrite` | 0.6979 | 0.6649 | 0.6756 | 0.9317 | 0.8162 | 0.8621 | 0.9196 | 1.0 | 0.0 |

## Limitations
- Questions in `golden_120.jsonl` are synthetically generated from the 60-document corpus.
- Offline ablation ran on CPU with deterministic hash-embedding & lexical reranker fallbacks; GPU runs with `BAAI/bge-small-en-v1.5` and `BAAI/bge-reranker-base` + live Ollama/Gemini judge will exhibit different absolute scores and variance.
