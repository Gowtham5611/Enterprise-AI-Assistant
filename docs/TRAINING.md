# Retrieval Training & Evaluation Pipeline

## Why We Fine-Tune Retrieval (Not the LLM)

We **do not** train or fine-tune the LLM from scratch. In an enterprise RAG system:
- The LLM's role is reasoning and synthesis over retrieved passages.
- Almost all accuracy gains and domain adaptation (company acronyms, policy phrasing, internal tables) come from fine-tuning the **retrieval stack**:
  1. **Dense Embedding Model** (`BAAI/bge-small-en-v1.5` -> fine-tuned with `MultipleNegativesRankingLoss`)
  2. **Cross-Encoder Reranker** (`BAAI/bge-reranker-base` -> fine-tuned on `(query, chunk, label)` pairs)

## Pipeline Stages (`backend/training/`)

1. **`generate_synthetic_qa.py`**: Samples indexed chunks, prompts the LLM for 2–3 realistic employee questions + reference answers per chunk, filters low-quality or verbatim-copied pairs, holds out 15% of documents completely for `data/golden.jsonl`, and writes `data/train.jsonl` and `data/val.jsonl`.
2. **`mine_hard_negatives.py`**: Retrieves top chunks with the base embedding model and keeps high-scoring wrong chunks (from other documents/pages) as hard negatives.
3. **`finetune_embeddings.py`**: Fine-tunes the embedding model with `MultipleNegativesRankingLoss` using `(question, positive, hard_negative)` triplets and evaluates `recall@5`, `MRR@10`, and `nDCG@10` via `InformationRetrievalEvaluator`.
4. **`finetune_reranker.py`**: Fine-tunes the `CrossEncoder` reranker on positive and hard-negative pairs.
5. **`export_feedback_pairs.py`**: Converts thumbs-up assistant answers and their cited chunks into positive pairs and thumbs-down answers into negative pairs, merging them into the training set.
6. **`evaluate.py`**: Runs the RAG pipeline on `data/golden.jsonl` for both baseline and candidate models, computing RAGAS metrics (`faithfulness`, `answer_relevancy`, `context_precision`, `context_recall`) plus retrieval metrics (`recall@5`, `MRR@10`, `nDCG@10`).
7. **`promote.py`**: Promotes the candidate model in `model_versions` (`is_active = True`) and triggers `scripts/reindex.py` only if it beats the baseline by `PROMOTION_MIN_DELTA` without regressing `faithfulness` beyond `MAX_FAITHFULNESS_REGRESSION`. Supports `--rollback` to revert to the previous active version.

## Latest Run Decision (2026-12-06)
- **Command**: `backend\.venv\Scripts\python scripts\eval_qa.py` (see [QA_EVAL.md](QA_EVAL.md))
- **Measured Recall@5**: **96.55% (28/29)** on `backend/tests/fixtures/qa_fedsecureai.jsonl` using `BAAI/bge-small-en-v1.5`, `Qdrant/bm25`, and `BAAI/bge-reranker-base`.
- **Decision**: Fine-tuning was **skipped** because Recall@5 (`0.9655`) already exceeded the `0.90` threshold after upgrading PDF parsing, 500–700 token section-prefixed chunking, placeholder down-weighting, and hybrid RRF + cross-encoder reranking.
- **Note**: On Windows hosts where `torch_python.dll` is blocked by Windows Application Control (`WinError 4551`), `fastembed` ONNX inference is used for `BAAI/bge-small-en-v1.5` and `BAAI/bge-reranker-base`; PyTorch fine-tuning (`make train`) should be run in Docker or a Linux/unrestricted Python environment when needed.
