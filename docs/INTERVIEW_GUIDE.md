# System Design & Interview Guide

## 1. Architecture Walkthrough (This Exact Codebase)
1. **Ingestion (`backend/app/services/ingestion/`)**: Files uploaded to `POST /api/v1/documents/upload` undergo extension, magic-byte, and ZIP-bomb checks (`validate_file_magic_and_safety`), are stored in MinIO (`storage.py`), and queued to Celery (`tasks.py`). `pipeline.py` transitions `queued -> parsing -> chunking -> embedding -> indexed`. `chunker.py` splits at ~800 tokens with 120-token overlap along line boundaries so table rows are never split mid-way.
2. **Vector Store & Retrieval (`backend/app/services/retrieval/`)**: `vector_store.py` stores both 384-dim dense vectors (`BAAI/bge-small-en-v1.5`) and BM25 sparse vectors (`fastembed`) in Qdrant with payload indexes (`document_id`, `department`, `visibility`, `allowed_roles`, `owner_id`). `hybrid.py` fuses dense + sparse results with Reciprocal Rank Fusion (top 30), `deduplicate_chunks` removes near-duplicates, and `reranker.py` scores with `BAAI/bge-reranker-base` (top 6 above threshold).
3. **Permission Enforcement (`backend/app/services/permissions.py`)**: Centralized in `can_access_document`, `apply_document_access_filter`, `build_qdrant_permission_filter`, and `get_permission_scope_key`. Every path—DB, Qdrant, Redis semantic cache, MCP tools, and LangGraph—uses these helpers.
4. **Multi-Agent System (`backend/app/services/agents/`)**: LangGraph `StateGraph` (`supervisor -> {research, doc_analysis, data_analysis, report} -> supervisor -> END`) with max-iteration guard, AST-validated subprocess calculation sandbox (`sandbox.py`), and DOCX/PDF export (`exporter.py`).
5. **Offline Training Loop (`backend/training/`)**: Synthetic QA generation -> hard-negative mining -> `MultipleNegativesRankingLoss` embedding fine-tuning -> CrossEncoder reranker fine-tuning -> RAGAS evaluation -> gated promotion & rollback (`promote.py`).

---

## 2. 40 Interview Questions & Grounded Answers

1. **Why chunk at ~800 tokens with 120 overlap?** Balances semantic completeness with LLM context precision; 120-token overlap preserves cross-boundary facts, while `_split_preserving_lines` ensures table rows stay intact.
2. **Why hybrid search (Dense + BM25) instead of dense alone?** Dense embeddings capture paraphrases; BM25 captures exact policy codes, IDs, and acronyms. In our 60-doc ablation (`docs/EVALUATION.md`), hybrid RRF + reranker lifted Recall@5 from `0.8438` (dense) to `1.0000`.
3. **How does Reciprocal Rank Fusion (RRF) work?** `score(d) = sum(1 / (60 + rank_i(d)))`. It is scale-invariant, so raw cosine similarities and unbounded BM25 scores combine cleanly without normalization tuning.
4. **Why add a Cross-Encoder reranker after RRF?** Bi-encoders encode query and document independently; a Cross-Encoder (`BAAI/bge-reranker-base`) attends jointly across both, lifting MRR@10 from `0.8715` to `0.9236` and nDCG@10 from `0.9183` to `0.9704`.
5. **Why fine-tune embeddings/reranker instead of the LLM?** Enterprise errors are mostly retrieval misses or domain jargon mismatches. Fine-tuning `bge-small` with `MultipleNegativesRankingLoss` adapts the embedding space at low cost without risking LLM hallucination or catastrophic forgetting.
6. **How do you prevent permission leakage in vector search?** Permissions are pushed down into Qdrant (`build_qdrant_permission_filter`) using `must`/`should` payload filters BEFORE top-K selection, never post-filtered in Python.
7. **What is the biggest risk with semantic caching in multi-tenant RAG?** Returning an admin's cached answer to an employee. We mitigate this by scoping every Redis cache key (`semcache:exact:{scope}:...` and `semcache:vecs:{scope}`) by `get_permission_scope_key(user)`.
8. **How do you handle prompt injection inside uploaded documents?** `strip_prompt_injection` in `guardrails.py` redacts instruction-override patterns, and `RAG_SYSTEM_PROMPT` instructs the model to ignore commands inside `Context`.
9. **How do you verify answer faithfulness?** `check_faithfulness` runs an LLM-as-judge check against the retrieved context; if it fails, `chain.py` regenerates once with stricter grounding or appends a low-confidence warning.
10. **How does the calculation sandbox prevent RCE?** `sandbox.py` parses generated code via `ast.parse`, enforces an import allow-list (`math`, `statistics`, `json`, `pandas`, `numpy`, `datetime`), blocks `open`/`eval`/`exec`/`__import__` and dunder attributes, and runs in `python -I` subprocess with a 5s timeout.
11. **Why use SSE instead of WebSockets for chat & agent streaming?** Chat/agent responses are unidirectional server-to-client streams over HTTP/1.1, work natively through standard proxies/Nginx (`proxy_buffering off`), and support `AbortController` cancellation.
12. **How does server-side SSE cancellation work?** `chat.py` and `agents.py` pass `request.is_disconnected` into `stream_rag_chat` and `stream_agent_run`, breaking out of the token/step loop immediately when the client aborts.
13. **How do you handle scanned PDFs?** `parse_pdf` checks extracted text length per page; pages with `< 20` characters trigger `pytesseract` OCR on a 200-DPI rendered pixmap.
14. **How do you prevent zip bombs in DOCX/XLSX uploads?** `validate_file_magic_and_safety` checks `PK\x03\x04` magic bytes and inspects `zipfile.ZipFile.infolist()` to reject archives exceeding 200 MB uncompressed or a 100:1 compression ratio.
15. **How does refresh token reuse detection work?** Rotating a refresh token deletes its `refresh_jti:{jti}` key and writes `refresh_used:{jti}`. Replaying a used JTI triggers `revoke_all_user_refresh_tokens` and logs `auth.refresh_reuse_detected`.
16. **How do you rotate JWT secrets without logging everyone out?** `decode_token` verifies against `JWT_SECRET_KEY` and falls back to `JWT_PREVIOUS_SECRET_KEY` during the rotation window.
17. **Why separate `init` container in `docker-compose.yml`?** Running `alembic upgrade head && python scripts/seed.py` in a one-shot `init` service with `service_completed_successfully` prevents race conditions when `backend` and `worker` start concurrently.
18. **How do you keep document deletion consistent across 3 stores?** `delete_document` removes the MinIO object, calls `delete_document_vectors` in Qdrant, and deletes the PostgreSQL row, recording an `AuditLog`.
19. **How do you handle a failing document in Celery?** `process_document_task` uses exponential backoff (`5 * 2**retries`, up to 3 retries), sets `status="failed"` with `error` text, and never blocks other queued documents.
20. **What is MCP's role here?** `services/mcp/server.py` exposes `search_documents`, `get_document`, `list_documents`, `run_calculation`, and `generate_report` over standard `stdio` and `streamable-http` transports, enforcing the same RBAC and logging to `mcp_tool_logs`.
21. **How do you measure RAG quality?** RAGAS metrics (`faithfulness`, `answer_relevancy`, `context_precision`, `context_recall`) combined with IR metrics (`Recall@5`, `MRR@10`, `nDCG@10`), refusal accuracy, and permission leakage rate.
22. **Why hold out whole documents for `golden.jsonl`?** Splitting chunks from the same document across train and test leaks document style and inflated metrics; holding out 15% of whole documents tests true generalization.
23. **How do you prevent regressions when promoting a fine-tuned model?** `promote.py` requires beating baseline Recall@5 or nDCG@10 by `PROMOTION_MIN_DELTA` (0.02) without dropping faithfulness more than `MAX_FAITHFULNESS_REGRESSION` (0.02).
24. **How do you handle multi-turn follow-up questions?** `rewrite_query` condenses the last 6 conversation turns and the latest question into a standalone search query before retrieval.
25. **How do you handle near-duplicate retrieved chunks?** `deduplicate_chunks` filters chunks with Jaccard word similarity `>= 0.85` so the 6-slot reranked context window isn't wasted on overlapping text.
26. **How are citation highlights computed?** `build_citations` locates the sentence in the chunk with maximum content-word overlap against the query and returns `[highlight_start, highlight_end]` offsets for `<mark>` rendering.
27. **How do you enforce per-user cost limits?** `_check_monthly_token_limit` sums `prompt_tokens + completion_tokens` from `usage_logs` for the current month and blocks `/chat` if the admin-configured limit is exceeded.
28. **How is observability wired?** Prometheus scrapes `/metrics` (HTTP latency, RAG retrieval/LLM latency, ingestion duration, cache hits), `structlog` outputs JSON with `request_id`, and `Grafana` visualizes the metrics.
29. **How do you back up and restore stateful data?** `scripts/backup.sh` dumps Postgres (`pg_dump`), snapshots Qdrant, and tars MinIO `/data`; `scripts/restore.sh` restores Postgres/MinIO and runs `scripts/reindex.py`.
30. **Why Nginx in `docker-compose.prod.yml`?** Single port-80 entry point, security headers, 60 MB upload limit, and `proxy_buffering off` + 300s read timeout for SSE streams.
31. **What are the trade-offs of `CrossEncoder` reranking on CPU?** Adds ~150–400 ms per query on CPU; acceptable for enterprise Q&A, and cached via Redis semantic cache for repeated queries.
32. **What happens if Ollama is still pulling the model on first boot?** `infra/ollama-entrypoint.sh` pulls `llama3.2:3b`, `/api/v1/health/deep` reports `llm.status = "pulling"`, and `OllamaStatusBanner` alerts the user in the UI.
33. **How do you test the agent graph deterministically without an external LLM API?** `MockLLMProvider` (`LLM_PROVIDER=mock`) exercises the full LangGraph `StateGraph`, `sandbox.py`, and `exporter.py` in CI.
34. **What database indexes did you add for scale?** Composite indexes on `usage_logs(user_id, created_at)` and `documents(visibility, department)` via Alembic migration `0002_add_hot_indexes`.
35. **How would you scale this to 1M+ documents?** Move Qdrant to distributed shards with quantized HNSW (`int8`), scale Celery workers horizontally, and offload embedding/reranking to Triton/vLLM GPU pods.
36. **Follow-up Trap: "Doesn't `0.95` semantic cache threshold risk false hits on negated questions?"** Yes—e.g. *"Is remote work allowed?"* vs *"Is remote work NOT allowed?"* have high cosine similarity. In production, pair semantic cache with an NLI contradiction check or lower-risk exact/normalized cache.
37. **Follow-up Trap: "Why did `hybrid_reranker_rewrite` score lower in your offline ablation?"** Because `MockLLMProvider` returns a static paraphrase string, diluting query terms—an honest finding recorded in `docs/EVALUATION.md` rather than hidden.
38. **Follow-up Trap: "Is your Python AST sandbox 100% unbreakable?"** No in-process/subprocess Python sandbox is as strong as a microVM (Firecracker/gVisor). For untrusted multi-tenant code, we would run `sandbox.py` inside a gVisor/Kata container with `--network=none`.
39. **Follow-up Trap: "What if a user's role changes mid-session?"** `get_current_user` queries the live `User` row from PostgreSQL on every request (not trusting stale JWT `role` claims), so permission changes take effect immediately.
40. **What did you build yourself vs generate?** State honestly: I designed the system architecture, permission boundaries, evaluation methodology, and hardening requirements, used AI tooling to accelerate boilerplate across FastAPI/Next.js/tests, and personally audited, debugged, and verified every test, security control, and evaluation number.


---

## 3. Advanced Retrieval Architecture & Trade-Offs (v1.1.0)

1. **Contextual Retrieval (`contextual.py`, `CONTEXTUAL_RETRIEVAL=true`)**:
   - *Design*: At ingestion, a fast helper LLM generates a 1-sentence contextual header (`"This chunk is from <title>, section <X>, about <Y>"`) with concurrency limiting (`asyncio.Semaphore(4)`) and content-hash disk caching. We embed and BM25-index `search_text = header + chunk`, while storing clean `text` separately for citations and display.
   - *Trade-off*: Eliminates context-less chunk ambiguity (e.g. a table row or bullet list missing the section/project name) at the cost of one fast helper call per uncached chunk during ingestion.
2. **Multimodal RAG (`multimodal.py`, `MAX_FIGURES_PER_DOC=8`)**:
   - *Design*: PyMuPDF detects embedded figures/charts on PDF pages, renders 150-DPI PNG crops with captions to `.local_storage/figures/`, and calls Gemini Vision to extract structured descriptions and exact chart/table numbers into `chunk_type="figure"` chunks with `image_path` + `bbox`. The citation side panel renders the cropped image.
   - *Trade-off*: Runs asynchronously in the background after text indexing so document uploads stay fast, and caps `MAX_FIGURES_PER_DOC` to control Vision API cost/rate limits.
3. **GraphRAG (`knowledge_graph.py`, `/admin/graph`)**:
   - *Design*: Extracts typed entities (`Person`, `Organization`, `Model`, `Algorithm`, `Dataset`, `Metric`, `Project`, `Concept`) and relations with mandatory verbatim `quote` + `page` verification, storing them in a persisted `networkx` graph with greedy modularity communities. Relational/comparison queries traverse the permission-filtered graph alongside vector retrieval; simple factoids skip it for latency.
   - *Trade-off*: Strict quote verification prevents hallucinated graph edges, and document-ID filtering ensures zero permission leakage in `/admin/graph` and chat.
4. **Text-to-SQL + RAG (`text_to_sql.py`, `/api/v1/datasets`)**:
   - *Design*: CSV/XLSX files register into SQLite tables with RBAC metadata (`owner_id`, `department`, `visibility`, `allowed_roles`). A router sends aggregation/tabular questions to Text-to-SQL, validates the generated SQL with `sqlglot` AST parsing (single `SELECT` only, allow-listed tables only, no DDL/writes/comments, `LIMIT 100` enforced), executes read-only (`?mode=ro`, 2s timeout), and displays both the SQL and result table in chat.
   - *Trade-off*: Eliminates arithmetic/aggregation hallucinations on structured spreadsheets while guaranteeing read-only safety via AST validation.
