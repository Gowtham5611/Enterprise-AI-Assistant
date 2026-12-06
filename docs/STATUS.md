# Project Milestone Status (2026-12-06 — Final Pass)

| Milestone | Status | Notes & Evidence |
| --- | --- | --- |
| **M1: Permissions & Isolation** | **DONE** | Private default on upload; unified RBAC across SQL/Qdrant/cache; immediate `invalidate_semantic_cache` + Qdrant `set_payload`; admin-only `Owner` column; Alembic migration `0004` + `scripts/cleanup_duplicates.py`; `test_permissions_isolation.py` + `e2e/two_user_isolation.spec.ts`. |
| **M2: Complete Document Understanding** | **DONE** | Page-level records, verbatim-grounded KV records (`kv_extractor.py`), document-derived glossary, fuzzy token match, pure-Python table extractor (33 tables on `FINAL_REPORT.pdf`), Vision figure analysis (8 figures), `coverage_report` + UI drawer, `test_m2_understanding.py`. |
| **M3: Answer Quality & Modes** | **DONE** | Concise vs Detailed depth/prompts/cache separation (`test_m3_modes_citations.py`), broader auto-retry before refusal, cited-only source chips (`filter_citations_used`), non-destructive verifier warning, clean Unicode LaTeX math (`lib/math.ts`) + Markdown tables. |
| **M4: Chat Responsiveness** | **DONE** | Immediate input clear + user bubble + streaming placeholder, sticky auto-scroll, SSE `status` events (`searching documents -> reading pages -> writing answer`), Stop button. |
| **M5: Real PDF Preview** | **DONE** | Range-enabled `/api/v1/documents/{id}/file`, `DocumentViewer` with native PDF `#page=&zoom=` preview + Extracted Text tab wired into `/documents` and `/chat` citations. |
| **M6: Report Generation & Download** | **DONE** | `exporter.py` renders structured DOCX/PDF tables, bullets, page numbers, zero raw markdown (`test_m6_reports.py` passed), plus Markdown export in `/research`. |
| **M7: 60-Question QA v2** | **DONE** | `docs/QA_EVAL.md`: 57/60 (95.00%) overall, 30/31 (96.77%) dev, 27/29 (93.10%) held-out, 100.00% Recall@5 (45/45), 10/10 unanswerable refusal, concise=20w vs detailed=219w. |
| **M8: Quality Gates & Git** | **IN PROGRESS** | Full `ruff`, `pytest`, `tsc`, `eslint`, `vitest`, `next build`, secret scan, commit & push `v1.0.2`. Docker & Playwright live screenshots unverified on this host. |
