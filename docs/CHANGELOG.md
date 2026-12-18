# Changelog

All notable releases for the **Enterprise AI Knowledge & Research Assistant** serverless AWS platform.

## [v1.0.17] - 2026-12-18
### Admin Portal Login, Background Session Limits, Chat Document Scoping, Performance & Mobile UX
- **Role-Separated Sign-In & Session Hardening**: Added `"User"` / `"Administrator"` segmented role tabs on `/login` (`portal: "user" | "admin"` in `POST /api/v1/auth/login`) with generic rejection and `/admin` redirect; removed the `"Open on your phone"` QR block from `/login`; added mobile header branding below `1024px`; enforced a `5`-minute background abandonment timeout (`visibilitychange` / `pagehide`), `30`-minute idle limit, `8`-hour absolute refresh ceiling (`abs_exp`, `REFRESH_TOKEN_EXPIRE_HOURS=8`), DynamoDB/Redis refresh revocation, and cross-tab sign-out via `BroadcastChannel`.
- **QR UI Scoping**: Restricted QR scanning (`"Scan QR"`) strictly to the `/chat` composer and `/documents` upload area (with row/viewer `"Share QR"` limited to `/documents`), dynamically scoped `"Scan QR Code"` in `CommandPalette` exclusively to those two routes, and added `frontend/e2e/qr-scope.spec.ts`.
- **Per-Conversation Document Scope Selector**: Added `Conversation.document_ids` (Alembic `0007`), `ChatRequest.document_ids` intersection validation with `apply_document_access_filter` (`403` when all requested IDs are unauthorized), scoped semantic cache keys, SQL/graph tool filtering, lightweight `Document` column projections, `"Ask in: All documents"` searchable multi-select / mobile bottom sheet + removable scope chips, `"Chat with this document"` row action, and `"Searched N documents"` indicators.
- **Latency & Streaming Optimizations**: Emitted initial SSE `status` events immediately at stream start before provider warmup; cached Qdrant verified collections (`_verified_collections`); passed prefetched query embeddings cleanly into `hybrid_retrieve`; parallelized dense + sparse Qdrant searches via `asyncio.gather`; skipped helper LLM rewrite on short standalone follow-ups (`<= 8` words); bypassed cold ONNX cross-encoder init in AWS Lambda mode in favor of instant lexical+RRF scoring; reused persistent Gemini/HTTP client pools; moved deep LLM faithfulness verification asynchronous (`fast_lexical_faithfulness` inline); increased `enterprise-rag-prod-api` memory to `1024 MB`; code-split `ChatWorkspace` & `DocumentViewer`; memoized `ChatMessageBubble`; added `requestAnimationFrame` token batching and message windowing (`40` initially).
- **Mobile Scroll Lock & Bottom Tab Bar**: Implemented `useStickToBottom` (`80px` threshold + `ResizeObserver` + `"Jump to latest"` pill + `100dvh`/`visualViewport` mobile sizing + `overscroll-y-contain`), replaced `router.replace` on new chats with `history.replaceState` to eliminate static-export hard reloads during streaming, added a `5`-tab fixed mobile bottom navigation bar (`>=44px` tap targets), collapsed document upload metadata under `"Upload options"`, added `touch-action: manipulation`, and added optimistic conversation rename/delete updates.

## [v1.0.15] - 2026-12-15
### Multimodal Intelligence, QR Codes, Approval Sign-Up & Visual Citations
- **Approval-Based Registration & Quotas**: Added `REGISTRATION_MODE=invite|approval|open` (defaulting to `approval` in AWS mode and `open` locally), strong password validation + honeypot + per-IP/email rate limits, pending user queue in `/admin/users` with approval/rejection/bulk-approve actions and sidebar count badge, `/terms` and `/privacy` policy pages, and per-user quotas (documents, storage, daily chat, daily vision, daily research) visible in `/settings` (Alembic `0006`).
- **Multimodal Document Ingestion & Shared Limiter**: Added `.png`, `.jpg`, `.jpeg`, `.webp`, and `.pptx` document support alongside EXIF/GPS stripping and decompression-bomb guards; generalized `EmbeddingRateLimiter` into a shared `ProviderRateLimiter` covering embeddings, vision (`VISION_RPM_BUDGET`, `VISION_TPM_BUDGET`), and LLM calls; extracted OCR text, structured charts, and Markdown/JSON tables for scanned PDF pages and up to `MAX_VISION_ITEMS_PER_DOC` (`30`) embedded figures per document.
- **Offline QR Code Decoding, Scanning & Sharing**: Added server-side barcode/QR decoding via `zxing-cpp` (no outbound URL fetching, typed URI parsing + risk flags), an in-browser camera/image `<QrScannerDialog>` (`jsqr`), `<QrShareDialog>` deep-link PNG/SVG generator (`qrcode`), and an `"Open on your phone"` QR code on `/login`.
- **Chat Attachments, Visual Citations & Answer Modes**: Added up to 3 image attachments per chat turn (`uploads/chat/<user>/` 1-day lifecycle, `"Add to knowledge base"` promotion), visual page previews (`derived/` WebP) with highlighted bounding boxes in the Citation Drawer, CSV export for extracted tables (`"AI-extracted, please verify"`), `"Documents only"` vs `"Documents + general knowledge"` mode toggle, and answer verification badges (`Verified` / `Partially verified` / `Unverified`).
- **Lambda Packaging & Edge Headers**: Split `pymupdf`, `pillow`, and `zxing-cpp` into a dedicated `arm64` `media_layer.zip` (`aws_lambda_layer_version.media`), added `uploads/chat/` and `derived/` S3 lifecycle/IAM prefix rules, and configured CloudFront `Permissions-Policy: camera=(self)` and CSP rules for S3/blob previews.

## [v1.0.14] - 2026-12-12
### Enterprise UI Redesign, Session Hardening & Quality Verification
- Added design system tokens (`frontend/src/design/tokens.ts`), UI primitives (`frontend/src/components/ui/`), self-hosted `Inter` and `JetBrains Mono` fonts (`next/font`), Light/Dark theme persistence, `Ctrl/Cmd+K` command palette, `404`/`error` boundaries, and documentation (`docs/DESIGN_SYSTEM.md`).
- Redesigned every workspace and administration screen (`/login`, `/register`, `/dashboard`, `/documents`, `/chat`, `/research`, `/agents`, `/settings`, `/admin/*`) with zero horizontal overflow across `390px`, `834px`, and `1440px` viewports.
- Hardened authentication behavior: cleared all default/demo credential inputs and placeholders from frontend code, switched token storage exclusively to `sessionStorage` (no cross-session auto-login), added `?next=` return redirects, cache clearing on sign-out, and configurable inactivity expiry (`NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES`, default `30`).
- Added a global `Footer` (`frontend/src/config/site.ts`, `frontend/src/components/footer.tsx`) with Connect links, author attribution, injected release badge, and live `/api/ready` status indicator across all pages.
- Audited before/after quality (`docs/UI_AUDIT.md`): achieved `0` serious/critical `@axe-core/playwright` violations across 12 routes and `100 / 100 / 100 / 100` Lighthouse scores on `/login` (desktop & mobile), plus refreshed README screenshots from the live CloudFront deployment.

## [v1.0.12 – v1.0.13] - 2026-12-09
### Durable Terraform Validation & CI Release Gate
- Resolved Terraform `Cycle` between `custom_domain` and `acm_certificate_arn` by moving the mutual consistency rule to a `lifecycle { precondition }` on `aws_cloudfront_distribution` and adding `scripts/check_variable_validations.py` to prevent cross-variable cycles in CI.
- Made `ci.yml` callable via `workflow_call` and gated `deploy.yml` (`needs: ci`) so tags cannot deploy unless every CI check passes; added `scripts/prepush_check.ps1` / `.sh` and updated `CONTRIBUTING.md`.

## [v1.0.10 – v1.0.11] - 2026-12-09
### Large-Document Resiliency, Optional Custom Domain & Admin Account Tools
- Added shared DynamoDB/Redis/in-memory `EmbeddingRateLimiter` (`GEMINI_EMBED_TPM_BUDGET=24000`, `GEMINI_EMBED_QUERY_RESERVE=3000`) and batched `GeminiEmbeddingProvider` (`GEMINI_EMBED_BATCH_SIZE=32`) with `RetryInfo.retryDelay` parsing across embeddings and LLM providers.
- Added incremental per-batch Qdrant persistence, `text_hash` same-owner deduplication, `pdf` repeated header/footer & tiny-page cleanup, and delayed SQS continuation messages (`INGEST_MAX_CONTINUATIONS=20`, `DelaySeconds=60`) so multi-megabyte PDFs resume without consuming DLQ retries or surfacing raw JSON errors in the UI.
- Added optional `custom_domain` and `acm_certificate_arn` CloudFront variables (external DNS / ACM validation), ACM read permissions in `infra/bootstrap`, `CUSTOM_DOMAIN` CORS propagation, and `LIVE_URL` env support in verification scripts.
- Disabled public self-registration by default in `DEPLOY_MODE=aws` (`REGISTRATION_ENABLED=false`), added admin `POST /api/v1/admin/users` + UI form, `scripts/list_users.py`, `scripts/reset_admin_password.py`, and updated `scripts/seed_admin.py` and `Makefile` (`reset-admin`, `list-users`, `show-url`).

## [v1.0.9] - 2026-12-08
### Hardening & Reliability
- Removed distribution-wide CloudFront `custom_error_response` overrides so `/api/*` `403` and `404` JSON responses pass cleanly instead of returning `/404.html`.
- Added `/admin` rewrite (`-> /admin/users.html`) in the CloudFront static-routes function and `frontend/src/app/admin/page.tsx`.
- Extended API Lambda timeout (`60s`) and CloudFront origin read timeout (`60s`) for long detailed RAG responses.
- Fixed IAM `ssm:GetParametersByPath` scope in `infra/terraform/iam.tf` to allow both the prefix ARN and `prefix/*`, cutting cold-start SSM roundtrips, and lazy-loaded agent/report dependencies in API routes.
- Made `GEMINI_EMBEDDING_MODEL`, `GEMINI_CHAT_MODEL`, and `EMBEDDING_DIMENSION` unified configuration values with Qdrant collection dimension verification on `/ready`.
- Added exponential-backoff retries across Gemini/Groq LLM and embedding calls, plus cross-document duplicate reuse in `pipeline.py` for pre-signed S3 uploads.
- Added `concurrency: deploy-production` and `timeout-minutes: 25` to `.github/workflows/deploy.yml`, lock-recovery docs in `docs/OPERATIONS.md`, read-only `viewer` role + `scripts/seed_viewer.py`, and `scripts/live_verify.py` (10-scenario live E2E suite).

## [v1.0.8] - 2026-12-08
- Switched `GeminiEmbeddingProvider` from deprecated `text-embedding-004` to `gemini-embedding-001` (`output_dimensionality: 768`).
- Updated `scripts/smoke_test.py` `/chat` payload (`mode: concise`) and `/api/health` (`healthy` status).

## [v1.0.6 – v1.0.7] - 2026-12-08
- Added `aws_lambda_permission.api_url_invoke` (`lambda:InvokeFunction`) for Function URL invocation.
- Preserved `*.dist-info` metadata and added `sqlalchemy[asyncio]` (`greenlet`) in `scripts/build_lambda.sh`; made `redis` and `celery` imports lazy in API routes.
- Deployed CloudFront distribution `E1LFDAXBNPAXRX` (Live demo) and synced static frontend bundle to S3 `site/`.

## [v1.0.3 – v1.0.5] - 2026-12-08
- Restored `GIT_DEFAULT_HASH: sha256` alongside standard `actions/checkout@v4` for SHA-256 repository checkouts.
- Updated OIDC trust policy in `infra/bootstrap/main.tf` to accept ID-qualified GitHub `sub` claims.
- Replaced per-function `reserved_concurrent_executions` with SQS `scaling_config { maximum_concurrency = 2 }` to align with AWS account concurrency quota (`10`).

## [v1.0.1 – v1.0.2] - 2026-12-07
- Initial serverless AWS architecture (`infra/bootstrap/`, `infra/terraform/`), S3 pre-signed URLs, SQS ingest/report Lambda workers, DynamoDB TTL cache/jobs/rate-limits, and Next.js static export.
