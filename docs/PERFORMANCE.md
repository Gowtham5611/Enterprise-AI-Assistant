# Chat & API Performance Optimization Report

## 1. Root Causes Measured (Before Optimization)

Profiling the `v1.0.16` production Lambda (`/aws/lambda/enterprise-rag-prod-api`, `512 MB`) and local 10-run SSE benchmarks identified six primary latency contributors:

1. **Delayed First SSE Status Event (`22,191 ms` cold p95 / `170 ms` warm p50)**: `stream_rag_chat` loaded the embedding provider, embedded the query, checked monthly token totals, and checked semantic cache before emitting the first `status` SSE frame.
2. **Repeated Qdrant Collection Checks (`4-8` round-trips per query)**: `search_dense` and `search_sparse` called `client.get_collections()` before every query vector rather than caching verified collections per warm process.
3. **Sequential Sparse/Dense Vector Search & Duplicate Query Embedding**: `chain.py` embedded the user query for semantic cache lookup and `hybrid_retrieve` re-embedded the identical text synchronously, then ran `search_dense` and `search_sparse` one by one on the event loop.
4. **Full `Document` ORM Transfer on Every Turn**: `chain.py` selected full `Document` rows (including large `extracted_pages` JSON blobs) just to read `(id, filename, status, progress_percent, page_count)`.
5. **Helper LLM Calls in Critical Path**: Synchronous `rewrite_and_classify_query` ran on every follow-up turn even for short self-contained queries, and `check_faithfulness` blocked `citations`/`done` at the end of every stream.
6. **AWS Lambda Memory / Cold-Start CPU Throttling**: At `512 MB`, `enterprise-rag-prod-api` measured `Init Duration` `p50 = 3,691.1 ms` and `p95 = 6,076.7 ms` across `8` cold starts (`max memory used = 279 MB`), plus `Duration` `p95 = 6,548.3 ms`.

## 2. Optimizations Implemented

- **Immediate SSE Progress Event (`chain.py`)**: Emit the initial `"searching N documents"` / `"searching documents"` `status` event at entry before embedding, provider warmup, or DB calls.
- **Qdrant Collection Verification Cache & Concurrent Search (`vector_store.py`, `hybrid.py`)**: Cache verified collections in `_verified_collections`, pass `prefetched_query_vector` into `hybrid_retrieve` via `embed_queries_cached`, narrow candidate retrieval to `top_n <= 20` when scoped to `<= 3` documents in concise mode, and execute dense + sparse searches concurrently with `asyncio.gather` + `asyncio.to_thread`.
- **Rule-Based Follow-Up Fast Path (`query_rewrite.py`)**: Skip the helper LLM rewrite call on follow-up turns of `<= 8` words with no coreference pronouns or continuation prefixes.
- **AWS Lambda Reranker & Connection Pooling (`reranker.py`, `embeddings.py`, `llm/provider.py`)**: Use instant lexical + RRF fusion in AWS Lambda mode (eliminating cold ONNX model load spikes), lazily reuse `genai.Client` instances, and share a keep-alive `httpx.AsyncClient` pool for OpenAI-compatible/Groq requests.
- **Non-Blocking Faithfulness Verification (`guardrails.py`, `chain.py`)**: Run `fast_lexical_faithfulness` before emitting `citations` and `done`, and schedule deep LLM verification asynchronously via `asyncio.create_task` after stream completion in non-Lambda environments.
- **Lightweight SQL Column Projection (`chain.py`)**: Query only `(Document.id, Document.filename, Document.status, Document.progress_percent, Document.page_count)` instead of full rows with `extracted_pages`.
- **API Lambda Memory Bump (`infra/terraform/lambda.tf`)**: Increased `enterprise-rag-prod-api` `memory_size` from `512 MB` to `1024 MB` for double vCPU throughput on cold starts.
- **Frontend Code-Splitting & Batched SSE Streaming (`chat/page.tsx`, `chat/[id]/page.tsx`, `chat-workspace.tsx`)**: Dynamically load `ChatWorkspace`, `DocumentViewer`, and `QrScannerDialog`; memoize `ChatMessageBubble` with `React.memo`; batch streamed `token` updates per `requestAnimationFrame` (~50 ms); and window long conversations (`40` messages initially with `"Show earlier messages"`).

## 3. Before / After Benchmark Results

Measured locally over 10 sequential single-document and 10 all-document queries (`Qdrant in-memory`, `BAAI/bge-small-en-v1.5`, `mock` LLM; Phase E run had `6` indexed documents vs `1` in Phase A):

| Metric | Phase A Before (`p50` / `p95`) | Phase E After (`p50` / `p95`) | Change (`p50` / `p95`) |
|---|---|---|---|
| **Single-doc `firstStatus`** | `170.3 ms` / `22,191.3 ms` | **`79.9 ms` / `95.8 ms`** | **-53% / -99.6%** |
| **All-docs `firstStatus`** | `168.9 ms` / `211.4 ms` | **`65.8 ms` / `133.1 ms`** | **-61% / -37%** |
| **Single-doc `firstToken`** | `253.7 ms` / `23,598.6 ms` | **`253.5 ms` / `18,300.7 ms`** | `-0.1%` / `-22%` |
| **All-docs `firstToken`** | `257.6 ms` / `335.1 ms` | **`228.7 ms` / `352.6 ms`** | **-11%** / `+5%` |
| **Single-doc `total`** | `391.7 ms` / `23,688.4 ms` | **`297.1 ms` / `18,331.0 ms`** | **-24% / -23%** |
| **All-docs `total`** | `375.6 ms` / `497.0 ms` | **`269.0 ms` / `396.7 ms`** | **-28% / -20%** |
| **Single-doc `retrieve`** | `82.0 ms` / `495.0 ms` | **`75.0 ms` / `330.0 ms`** | **-9% / -33%** |
| **All-docs `retrieve`** | `92.0 ms` / `113.0 ms` | **`71.0 ms` / `108.0 ms`** | **-23% / -4%** |

## 4. Quality Gate (RAGAS Offline Evaluation)

Evaluated with `backend/training/evaluate.py --no-db` (`30` golden samples) after all Phase E changes:

- **Status**: `passed: true`
- **Faithfulness**: `0.9829`
- **Answer relevancy**: `0.7358`
- **Context precision**: `0.7815`
- **Context recall**: `0.9840`
- **Retrieval Recall@5 / MRR@10 / NDCG@10**: `0.82` / `0.75` / `0.78`
