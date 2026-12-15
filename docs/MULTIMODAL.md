# Multimodal Intelligence, Visual Citations & Approval Signup Architecture

## 1. Recon Summary (Baseline Architecture & Limits)

### Current Ingestion & Retrieval Stack
- **Parsers (`backend/app/services/ingestion/parsers.py`)**: Extracts text and markdown tables across PDF (PyMuPDF `get_text("blocks")` two-column reading order + table detection), DOCX, XLSX/XLS, CSV, TXT, and MD.
- **Multimodal (`backend/app/services/ingestion/multimodal.py`)**: Currently extracts PDF figure crops (`min width 80, height 60`) locally into `.local_storage/figures/` and calls Gemini directly without routing through the shared rate limiter, without EXIF stripping, without S3 `derived/` storage, and without perceptual-hash logo filtering or QR decoding.
- **Chunker (`backend/app/services/ingestion/chunker.py`)**: Builds structure-aware `DocumentChunk` items (`content | card | summary | figure | table`, `page`, `section_title`, `image_path`, `bbox`).
- **Pipeline (`backend/app/services/ingestion/pipeline.py`)**: Downloads document bytes from S3/local storage, checks SHA-256 content hashes (idempotency & cross-document reuse), parses pages, generates Document Cards + KV records, optionally contextualizes chunks, embeds via batched `GeminiEmbeddingProvider` (`GEMINI_EMBED_BATCH_SIZE=32`) governed by DynamoDB/Redis `EmbeddingRateLimiter` (`GEMINI_EMBED_TPM_BUDGET=24000`, `GEMINI_EMBED_QUERY_RESERVE=3000`), upserts deterministic `uuid5` points incrementally to Qdrant, and enqueues `DelaySeconds=60` SQS continuation messages if Lambda time approaches the safety margin.
- **Auth & Rate Limiting (`backend/app/api/auth.py`, `backend/app/core/rate_limit.py`)**: Uses Argon2 password hashing, JWT access/refresh rotation, fixed-window DynamoDB/Redis rate limits (`DYNAMODB_RATELIMIT_TABLE`), and a boolean `REGISTRATION_ENABLED` flag (`false` by default in `DEPLOY_MODE=aws`).

### Baseline Lambda Package Sizes (`2026-12-12`, S3 Artifact Bucket)
| Artifact | Baseline Size (Bytes) | Baseline Size (MB) | Limit & Strategy |
|---|---:|---:|---|
| `deps_layer.zip` | `67,244,429` | `64.13 MB` | Near `69 MB` AWS S3 single-layer zip upload ceiling |
| `api.zip` | `157,697` | `0.15 MB` | Application package (`backend/app`) |
| `ingest_worker.zip` | `159,225` | `0.15 MB` | Application package + worker handler |
| `report_worker.zip` | `159,242` | `0.15 MB` | Application package + report handler |
| `ingest_trigger.zip` | `1,609` | `< 0.01 MB` | Standalone stdlib S3-to-SQS trigger |

**Packaging Strategy**:
- `deps_layer.zip` has only ~`4.9 MB` of headroom below the AWS single-layer `69 MB` zip ceiling. Adding `pymupdf` (`~18.57 MB` for `pymupdf==1.25.5` arm64 wheel vs `65.18 MB` for `2.2`), `pillow` (`~6.22 MB` arm64 wheel), and `zxing-cpp` (`~1.00 MB` arm64 wheel) inside a **second dedicated layer (`media_layer.zip`, ~26 MB zipped)** keeps both layers well under `69 MB` each and keeps total unpacked function + layer footprint under AWS's `250 MB` limit.
- `segno` (`0.07 MB` pure Python wheel) is kept strictly in test/dev dependencies (`pyproject.toml [dev]` + `docs/qr-live-demo.png` generator) and is not needed in production Lambda layers.

---

## 2. Data Model Design

### Database (`users`, `documents`, `conversations`)
1. **`users` table (Alembic `0006_approval_signup_and_quotas`)**:
   - `status`: `String(32)` (`pending | active | disabled`, indexed; existing rows backfill to `active` if `is_active=True` else `disabled`). `is_active` remains synchronized (`status == "active"`) for backward compatibility.
   - `requested_department`: `String(128)`, nullable.
   - `approved_by`: `Uuid` nullable FK -> `users.id` (`ON DELETE SET NULL`).
   - `approved_at`: `DateTime(timezone=True)` nullable.
   - Per-user nullable integer quota overrides (`quota_max_documents`, `quota_max_storage_mb`, `quota_daily_chat_messages`, `quota_daily_image_analyses`, `quota_daily_research_jobs`), falling back to global config defaults (`10`, `50 MB`, `100/day`, `20/day`, `5/day`).
2. **`conversations` table**:
   - `answer_mode`: `String(32)` (`ground_only | general_knowledge`, default `ground_only`), persisted per conversation so reloading restores the toggle state.
3. **`documents` & chunk payload**:
   - `Document.extracted_pages` entries expand to include optional `preview_image_key`, `page_width`, `page_height`, `spans` (compact normalized word/line boxes or matched on demand), and `vision_items_total` / `vision_items_analyzed` counts in `coverage_report`.
   - Qdrant chunk payload adds:
     - `source_type`: `text | ocr | figure | chart | table_image | qr` (alongside existing `chunk_type`)
     - `page`: `int` (verified page index, never model-invented)
     - `bbox`: `list[float]` (`[x0, y0, x1, y1]` in normalized `0..1` coordinates or page points with explicit dimensions)
     - `image_key`: `str | None` (object storage key under `derived/<doc_id>/...`, served via short-lived pre-signed GET URLs after permission checks)
     - `caption`: `str | None`

---

## 3. Feature & API Flows

### Phase 1: Approval-Based Signup & Quotas
- **`REGISTRATION_MODE`**: `Literal["invite", "approval", "open"]` (`approval` default when `DEPLOY_MODE=aws`, `open` default when `DEPLOY_MODE=local`; legacy `REGISTRATION_ENABLED=false` maps to `invite`, `true` preserves `approval`/`open` unless explicitly `invite`).
- **`POST /api/v1/auth/register`**:
  - Rejects `invite` mode (`403`).
  - Validates password policy (min 10 chars, uppercase, lowercase, digit, rejects common passwords).
  - Validates `terms_accepted=True`, rejects filled honeypot (`website` field) cleanly, applies per-IP and per-email DynamoDB/Redis rate limits, checks optional `ALLOWED_SIGNUP_DOMAINS`, and checks `AUTO_APPROVE_DOMAINS`.
  - Forces `role="employee"`. Always returns a generic `202`/`201` `"Request received"` payload in `approval` mode (including when an email already exists) so account existence is never leaked.
  - Pending users authenticating via `POST /auth/login` with valid credentials receive a clear `403` `"Your account is awaiting administrator approval"`.
- **Admin Queue & Quotas**:
  - `GET /api/v1/admin/users?status=pending`, `POST /api/v1/admin/users/approve` (single & bulk approve with role/department/quota overrides), `POST /api/v1/admin/users/{id}/reject`, and quota/usage metering endpoint `GET /api/v1/users/me/quotas` (`GET /api/v1/admin/overview` pending count for sidebar badge).

### Phase 2: Multimodal Ingestion & Shared Rate Limiter
- **Image Document Uploads**: Accepts `.png`, `.jpg`, `.jpeg`, `.webp` up to `10 MB` with Pillow magic-byte validation, `MAX_IMAGE_PIXELS` decompression-bomb guard, EXIF/GPS stripping on a clean re-encoded derived asset stored under `derived/<doc_id>/source.webp` plus `thumbnail.webp`.
- **Vision Service (`backend/app/services/ingestion/vision.py`)**:
  - Provider abstraction (`GeminiVisionProvider` primary, `GroqVisionProvider` optional, `MockVisionProvider` deterministic for unit/integration tests).
  - Uses shared `ProviderRateLimiter` (generalized from `EmbeddingRateLimiter`) tracking RPM and TPM buckets per provider in DynamoDB (`vision_rpm`, `vision_tpm`, `llm_rpm`, `llm_tpm`, `embed_tpm`) with `retryDelay` parsing and worker deadline awareness (`INGEST_SAFETY_MARGIN_SECONDS`).
  - Returns schema-validated JSON (`ocr_text`, `description`, `tables`, `charts`, `key_values`, `language`, `has_handwriting`, `confidence`), ignoring any page numbers emitted by the model.
- **PDF / DOCX / PPTX Extraction**:
  - Pre-renders page previews as `.webp` under `derived/<doc_id>/pages/p<n>.webp` for visual citations.
  - Routes scanned pages without text layers to Vision OCR; extracts embedded images > ~`150×150` px (`PyMuPDF`, `python-docx` media parts, PPTX ZIP slide media), deduplicates via perceptual hash (`dhash`), skips recurring header/footer logos (> 30% of pages), and caps `MAX_VISION_ITEMS_PER_DOC` (default `30`), leaving remaining candidates recorded with an `"Analyze more"` endpoint (`POST /api/v1/documents/{id}/analyze-more`).

### Phase 3: QR Code Decoding, Scanning & Sharing
- **Backend Decoder (`backend/app/services/ingestion/qr.py`)**: Uses `zxing-cpp` over rendered pages, full image uploads, and extracted regions (multi-rotation pass if needed). Parses payload types (`url`, `email`, `phone`, `wifi`, `vcard`, `geo`, `payment_uri`, `text`), extracts host/domain risk flags (punycode `xn--`, raw IP literal host, URL shorteners), and emits `source_type="qr"` chunks. **Never performs outbound HTTP fetches on decoded URLs.**
- **Frontend Scanner & Generator**: Lazy-loaded `jsQR` scanner (`Scan QR` in Chat & Documents with `getUserMedia` + image-file upload fallback), Share QR modal (PNG & SVG export encoding only the app deep link `/documents?doc=<id>&page=<n>` or `/documents/<id>?page=<n>`), and static `docs/qr-live-demo.png` surfaced on `/login`.

### Phase 4: Chat Image Attachments, Visual Citations, Exports & Answer Modes
- **Chat Image Attachments**: Up to `3` images (`5 MB` each) uploaded via `POST /api/v1/chat/attachments/upload-url` to `uploads/chat/<user_id>/...` (24-hour S3 lifecycle expiration), passed to multimodal vision/chat model alongside RBAC-filtered document chunks, with `"Add to knowledge base"` promotion action (`POST /api/v1/chat/attachments/promote`) and daily image-analysis quota tracking.
- **Visual Citations**: `GET /api/v1/documents/{id}/pages/{page}/preview` issues short-lived pre-signed GET URLs (after `can_access_document` check) for `derived/<doc_id>/pages/p<page>.webp`, accompanied by normalized bounding boxes so the citation drawer overlays an accessible highlighted box over the cited text span, figure, or QR region.
- **Structured Table Export**: `GET /api/v1/documents/{id}/tables/export?format=csv|xlsx&page=...` and client/server table export from chat tables labelled `"AI-extracted, please verify"`.
- **Answer Modes & Evidence Indicator**: Composer toggle (`ground_only` "Documents only" vs `general_knowledge` "Documents + general knowledge") persisted on `Conversation.answer_mode`; assistant messages store and render `verification_status` (`verified | partially_verified | unverified`) derived from faithfulness checking.

---

## 4. CloudFront Security Headers & S3 Policy Changes
- **`infra/terraform/cloudfront.tf`**: Update `aws_cloudfront_response_headers_policy.security_headers`:
  - Add `custom_headers_config` setting `Permissions-Policy: camera=(self), microphone=(), geolocation=()` so browser QR camera scanning works strictly on the same origin.
  - Add `content_security_policy` permitting `img-src 'self' data: blob: https://*.s3.ap-south-1.amazonaws.com https://*.s3.amazonaws.com;` (so short-lived S3 pre-signed image previews and local `blob:`/`data:` QR previews render cleanly) while keeping `default-src 'self'`, `object-src 'none'`, `frame-ancestors 'none'`, and `connect-src 'self'` strict.
- **`infra/terraform/s3.tf` & `iam.tf`**:
  - Add S3 lifecycle rules expiring `uploads/chat/` after `1` day (`24h`) and cleaning up `derived/` (`90` days or aligned with document deletion).
  - Extend `api` and `ingest_worker` IAM policies cleanly to `derived/*` and `uploads/chat/*` prefixes with least privilege.

---

## 5. Security & Untrusted Input Safeguards
1. **Prompt Injection Defense**: All text produced by Vision OCR, figure captions, table extraction, and QR payloads passes through `strip_prompt_injection()` before storage/prompt assembly and is wrapped in untrusted-content delimiters so instructions inside uploaded images/QRs are ignored.
2. **Zero SSRF on QR Payloads**: QR decoders are purely offline string parsers; decoded URLs are never fetched or resolved server-side.
3. **Decompression Bombs & Metadata Scrubbing**: Pillow `MAX_IMAGE_PIXELS` enforced before pixel decode; EXIF/GPS stripped on stored/derived copies.
4. **Neutral Error & Limit Phrasing**: All rate-limit messages, UI controls, quota responses, and documentation use neutral terminology (`usage limits`, `provider rate limits`).

---

## 6. Next (Deferred)
- Native XLSX workbook formatting for extracted visual tables (CSV table export is enabled in v1.0.15).
- Live Groq Vision integration tuning beyond unit/interface support (Gemini Vision + deterministic mock active in v1.0.15).
- Adaptive perceptual-hash clustering thresholds across multi-column magazine layouts.
- Word/span-level coordinate overlays for plain PDF text citations (page preview + figure/QR bounding-box highlighting shipped in v1.0.15).
- Prompt 2 UI aesthetic polish and refreshed end-to-end visual audit captures.
