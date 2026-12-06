# Architectural & Product Assumptions

This document records design decisions made where specifications were open to standard interpretation.

1. **Repository Root**: Files are organized directly at the workspace root (`backend/`, `frontend/`, `infra/`, `docs/`, `scripts/`, `docker-compose.yml`, `Makefile`, `.env.example`, `README.md`, `.github/workflows/ci.yml`).
2. **Authentication & Tokens**:
   - Password hashing uses `argon2-cffi` via `passlib` / direct `argon2` PasswordHasher.
   - Access tokens (15 min) and refresh tokens (7 days) are JWTs signed with HS256. Refresh tokens include a unique `jti` stored/revoked in Redis on logout and rotation.
   - Registration defaults new users to the `employee` role; `admin` and `manager` roles are assigned via seeding or by an `admin` in `/admin/users`.
3. **RBAC & Document Permissions**:
   - Roles: `admin`, `manager`, `employee`.
   - Document visibility: `private` (owner only), `department` (users in the same `department`), `company` (all authenticated users), `custom_roles` (users whose role or user ID appears in `document_access`).
   - `admin` can manage permissions and view admin dashboards; `admin` and `manager` can see department/company documents in their scope, while `admin` has full administrative access.
4. **Local-First Models**:
   - Default LLM provider is `ollama` (`llama3.2:3b` or configurable via `OLLAMA_MODEL`), with `gemini` and `openai` selectable via `LLM_PROVIDER`.
   - Default embeddings use `BAAI/bge-small-en-v1.5` (384-dim) via `sentence-transformers` and sparse BM25 via `fastembed`.
   - Default reranker uses `BAAI/bge-reranker-base` via `sentence-transformers` `CrossEncoder`.
5. **Testing & CI Without External Services**:
   - Unit and integration tests use SQLite (aiosqlite) or mocked/in-memory stores where appropriate, plus a stubbed LLM provider so `pytest` runs fast and deterministically without requiring live Ollama/OpenAI/Gemini keys.
6. **Frontend State & Routing**:
   - Next.js 14 App Router with TypeScript `strict: true`, Tailwind CSS, shadcn/ui-style components, TanStack Query for server state, and Zustand for auth/UI state.
   - Auth tokens are stored in memory + `localStorage` for SPA persistence across reloads, with automatic silent refresh on `401` responses.
7. **Answer Quality & Model Enforcement**:
   - `ALLOW_LOCAL_FALLBACKS` defaults to `false` in production and local runs (`scripts/run_local_backend.py`); hash embeddings, lexical reranking, and `MockLLMProvider` are disabled unless `ALLOW_LOCAL_FALLBACKS=true` is explicitly set (used only in `backend/tests/conftest.py`).
   - On Windows hosts where Windows Application Control blocks `torch_python.dll` (`WinError 4551`), `LocalSentenceTransformerProvider` and `_load_cross_encoder` automatically use `fastembed` ONNX Runtime (`BAAI/bge-small-en-v1.5` and `BAAI/bge-reranker-base`) so real neural models execute without falling back to hash/lexical scoring.
   - Similarly, if PyMuPDF's `_features` DLL for `page.find_tables()` is blocked by Application Control, `parse_pdf` caches that result and proceeds with two-column block-sorted extraction and header/footer stripping.
   - `backend/.local_storage/` contained `FINAL_REPORT.pdf`, `FINAL_RESEARCH_PAPER_IEEE.pdf`, and `Final_Research_Paper_Taylor.pdf` (`research-report.pdf` was not present on disk); `qa_fedsecureai.jsonl` and `eval_qa.py` evaluate against those 3 uploaded PDFs.
   - Because Ollama and `GEMINI_API_KEY` / `OPENAI_API_KEY` are not configured on this host, `eval_qa.py` measures real retrieval Recall@5, placeholder suppression, and raw-chunk checks using `BAAI/bge-small-en-v1.5`, `Qdrant/bm25`, and `BAAI/bge-reranker-base`, and records the LLM status in `docs/QA_EVAL.md`.
