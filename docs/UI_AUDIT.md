# UI & UX Audit Report — Enterprise AI Knowledge & Research Assistant

**Audit Date:** 2026-12-11
**Target Environment:** Local full-stack build (`http://localhost:3000` + `http://127.0.0.1:8000`)
**Screenshots Captured:** `docs/ui-audit/before/` (19 routes across `1440px`, `834px`, and `390px` viewports, plus login error state)

---

## 1. Automated Baseline Metrics

### Lighthouse Scores (Before — Public Entry Routes)
| Page | Viewport | Performance | Accessibility | Best Practices | SEO | Primary Findings |
|---|---|---:|---:|---:|---:|---|
| `/login` | Desktop (1440) | 100 | 98 | 96 | 100 | Missing `favicon.ico` triggers HTTP `404` console error; no `<main>` or `<h1>`; system font stack |
| `/login` | Mobile (Moto G Power) | 99 | 98 | 96 | 100 | Same `404` asset error; bare card on flat surface without responsive brand framing |

### `@axe-core/playwright` Accessibility Scan (Before — `1440x900`)
| Route | Critical | Serious | Moderate | Minor | Specific Violation IDs |
|---|---:|---:|---:|---:|---|
| `/login` | 0 | 0 | 3 | 0 | `landmark-one-main`, `page-has-heading-one`, `region` (5 nodes) |
| `/register` | 0 | 0 | 3 | 0 | `landmark-one-main`, `page-has-heading-one`, `region` (7 nodes) |
| `/dashboard` | 0 | 1 | 2 | 0 | `color-contrast` (serious, 1 node), `heading-order`, `region` |
| `/documents` | 2 | 1 | 2 | 0 | `select-name` (critical, 2 selects), `color-contrast` (serious), `heading-order`, `region` |
| `/chat` | 0 | 1 | 2 | 0 | `color-contrast` (serious), `landmark-unique`, `region` |
| `/research` | 2 | 1 | 2 | 0 | `label` (critical), `select-name` (critical), `color-contrast` (serious), `heading-order`, `region` |
| `/agents` | 0 | 1 | 2 | 0 | `color-contrast` (serious), `heading-order`, `region` |
| `/settings` | 2 | 1 | 2 | 0 | `label` (critical, 2 inputs lacking `htmlFor`/`id`), `color-contrast` (serious), `heading-order`, `region` |
| `/admin/users` | 5 | 1 | 2 | 0 | `select-name` (critical, 5 selects), `color-contrast` (serious), `heading-order`, `region` |

---

## 2. Page-by-Page Rubric Scoring (0–10 Scale)

Rubric dimensions:
**VH** = Visual Hierarchy, **TY** = Typography, **SG** = Spacing/Grid, **CC** = Colour & Contrast, **DS** = Design System Consistency, **RS** = Responsiveness, **LE** = Loading/Empty/Error States, **A11Y** = Accessibility, **MC** = Microcopy, **PP** = Perceived Performance.

| Page / Route | VH | TY | SG | CC | DS | RS | LE | A11Y | MC | PP | Avg | Key Evidence (`docs/ui-audit/before/`, source files) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `/login` | 4 | 4 | 5 | 7 | 4 | 6 | 4 | 6 | 5 | 7 | **5.2** | `login_1440.png`: basic centered card, placeholder email credential in `login/page.tsx`, missing `<h1>`/`<main>`, zero invitation-only state |
| `/register` | 4 | 4 | 5 | 7 | 4 | 6 | 5 | 6 | 5 | 7 | **5.3** | `register_1440.png`: plain form card, corporate-domain placeholder in `register/page.tsx`, missing `<h1>`/`<main>` |
| `/dashboard` | 5 | 5 | 5 | 6 | 5 | 3 | 4 | 6 | 6 | 6 | **5.1** | `dashboard_390.png`: `156px` horizontal overflow; no usage chart, no average latency KPI, no quick actions or skeleton loaders |
| `/documents` | 5 | 5 | 5 | 6 | 4 | 5 | 5 | 4 | 6 | 6 | **5.1** | `documents_1440.png`: `ACTIONS` header clipped on right edge, unlabelled native `<select>`, no bulk actions, no structured progress bar |
| `/chat` | 6 | 5 | 5 | 6 | 5 | 4 | 5 | 6 | 6 | 6 | **5.4** | `chat_390.png`: conversation list completely inaccessible on mobile; no conversation search, citation side drawer cramped, `localStorage` chat mode |
| `/research` | 5 | 5 | 5 | 6 | 4 | 6 | 4 | 4 | 6 | 6 | **5.1** | `research_1440.png`: `select-name` + `label` critical axe errors; single-line `<Input>` truncates topic prompt instead of multiline `<Textarea>` |
| `/agents` & `/agents/[id]` | 5 | 5 | 5 | 6 | 5 | 6 | 4 | 6 | 6 | 6 | **5.4** | `agents_1440.png`, `agents-detail_1440.png`: minimal step display without visual timeline stepper or status skeleton |
| `/admin/users` | 5 | 5 | 4 | 6 | 4 | 5 | 5 | 3 | 6 | 6 | **4.9** | `admin-users_1440.png`: 5 critical `select-name` axe failures; clipped password placeholder in cramped 5-col inline row; no modal dialog or confirmation |
| `/admin/permissions` | 5 | 5 | 5 | 6 | 4 | 6 | 4 | 5 | 6 | 6 | **5.2** | Native unstyled selects, inconsistent spacing relative to `/documents` |
| `/admin/usage` | 6 | 5 | 5 | 6 | 5 | 6 | 4 | 6 | 5 | 6 | **5.4** | `admin-usage_1440.png`: restricted label wording in heading/nav; raw list items without empty/loading skeletons |
| `/admin/errors`, `/feedback`, `/evaluation`, `/graph`, `/mcp` | 5 | 5 | 5 | 6 | 4 | 5 | 4 | 5 | 5 | 6 | **5.0** | Inconsistent native tables, missing breadcrumbs, no design-system `Table`/`EmptyState`/`Skeleton` primitives |
| `/settings` | 4 | 5 | 5 | 6 | 4 | 6 | 4 | 4 | 6 | 7 | **5.1** | 2 critical `label` axe failures (`htmlFor` omitted); missing active session & idle-timeout visibility |
| `404` Not Found | 2 | 3 | 3 | 7 | 1 | 6 | 2 | 6 | 3 | 8 | **4.1** | `not-found_1440.png`: unbranded Next.js default black-and-white error view with no navigation back to workspace |

---

## 3. Top 15 Problems Ranked by Impact

1. **Token Persistence in `localStorage` & Automatic Cross-Session Sign-In** (`frontend/src/store/auth.ts`, `auth-guard.tsx`, `chat-workspace.tsx`)
   - Zustand `persist` stores `accessToken`, `refreshToken`, and `user` in `localStorage`, automatically signing users back in across new visits/tabs, and `auth-guard.tsx` drops the return path when redirecting unauthenticated users.
2. **Hardcoded Corporate Example Placeholders & Prefilled Experience Gaps** (`frontend/src/app/login/page.tsx`, `register/page.tsx`)
   - Email inputs include corporate domain placeholders and password inputs lack show/hide controls or explicit `autoComplete="off"`; AWS invitation-only guidance is hidden on `/login` rather than clearly communicated.
3. **Critical Form Accessibility Failures on Core Pages** (`documents/page.tsx`, `research/page.tsx`, `settings/page.tsx`, `admin/users/page.tsx`)
   - Multiple `<select>` elements (`5` on `/admin/users`, `2` on `/documents`, `1` on `/research`) have no `aria-label` or associated `<label>`, and `/settings` profile inputs lack `htmlFor`/`id` bindings (`@axe-core/playwright` critical failures).
4. **Serious WCAG AA Color-Contrast Failure in Banner/Badges Across Authenticated Shell** (`ollama-banner.tsx`, `app-shell.tsx`)
   - Warm amber dev badge text fails WCAG 2 AA `4.5:1` contrast (`@axe-core/playwright` `color-contrast` serious failure on all 7 authenticated pages tested).
5. **156px Horizontal Overflow on Mobile Dashboard (`390px`)** (`dashboard_390.png`)
   - Unbroken activity strings and badge rows push `document.documentElement.scrollWidth` `156px` beyond the `390px` mobile viewport.
6. **Table Overflow / Clipped Column Headers (`ACTIONS`) on Documents (`1440px`)** (`documents_1440.png`)
   - Fixed/cramped column sizing clips the `ACTIONS` header at the right edge of the card container, and there is no bulk selection or drawer-based inspector.
7. **Mobile Chat History Inaccessible on Phones (`390px`)** (`chat_390.png`, `chat-workspace.tsx`)
   - The conversation list sidebar is hidden below desktop breakpoints without a mobile drawer/sheet trigger, locking mobile users out of conversation switching and search.
8. **Missing Brand Identity, Self-Hosted Typography, & Visual Design System** (`layout.tsx`, `globals.css`, `components/ui/`)
   - No brand logo mark/wordmark, favicons (`404` on `/favicon.ico`), or Open Graph metadata; renders browser default `ui-sans-serif`; only 4 basic UI primitives (`button`, `card`, `input`, `badge`).
9. **Unbranded Default 404 & Missing Route Error Boundaries** (`not-found_1440.png`)
   - No `not-found.tsx` or `error.tsx`; broken URLs display Next.js's bare developer 404 screen.
10. **No Keyboard Command Palette, Breadcrumbs, or Collapsible Desktop Sidebar** (`app-shell.tsx`)
    - 14 flat links without collapsible rail, page breadcrumbs, or `Cmd/Ctrl+K` quick jump/actions.
11. **Missing Skeleton Loading & Structured Empty/Error States** (`dashboard/page.tsx`, `documents/page.tsx`, `research/page.tsx`, `agents/page.tsx`)
    - Pages flash `0` KPI metrics or plain text strings during fetches instead of layout-matched `Skeleton` placeholders and actionable `EmptyState` cards.
12. **Cramped Inline Admin Forms & Clipped Input Placeholders** (`admin-users_1440.png`, `research_1440.png`)
    - User creation uses a tight 5-column row (truncating password placeholder), no confirmation dialogs for destructive deactivation, and Research uses a 1-line `<Input>` that truncates prompts.
13. **Missing Landmark Structure (`<main>`, `<h1>`, Unique `<aside>`)** (`login/page.tsx`, `register/page.tsx`, `app-shell.tsx`, `chat-workspace.tsx`)
    - Triggers `landmark-one-main`, `page-has-heading-one`, `landmark-unique`, and `region` axe violations on login, register, and workspace routes.
14. **Missing Global "Connect" Footer & Live `/api/ready` Operational Pill** (`app-shell.tsx`, `login/page.tsx`)
    - No persistent attribution, portfolio/GitHub/LinkedIn/email links, release version badge, or live operational indicator.
15. **Restricted Word Usage & Heavy Initial Bundle Coupling** (`app-shell.tsx`, `admin/usage/page.tsx`, `chat-workspace.tsx`)
    - Navigation/heading wording uses a restricted word (`Usage & Cost`), and `react-markdown` / `recharts` are eagerly imported instead of lazily loaded.

---

## 4. Planned Remediation (Phases 2–6)

- **Phase 2 (Design System & App Shell):** Self-hosted `next/font/google` (`Inter` + `JetBrains Mono`), SVG logo/wordmark & bundled favicons + OG image, CSS-variable light/dark token architecture with persistent theme toggle (theme-only storage), full accessible `components/ui/` primitive library, collapsible sidebar, `Ctrl/Cmd+K` command palette, breadcrumbs, `not-found.tsx`, and `error.tsx`.
- **Phase 3 (Screen Redesigns):** Split-screen enterprise `/login` & `/register` with AWS invitation-only callout, upgraded Dashboard (KPIs, usage chart, latency, quick actions), Documents (dropzone, queue progress bars, bulk actions, accessible filters, clean table), Chat (searchable history + mobile drawer, Markdown + citation drawer, prompt suggestions), Research/Agents (visual stepper timeline, document comparison, report download), Admin tables + dialogs + Settings (theme, profile, session controls).
- **Phase 4 (Sign-In Security):** Remove all corporate placeholder domains/hints, `autoComplete="off"` on email & `current-password` on password, move auth state from `localStorage` to `sessionStorage` with idle-timeout auto-sign-out (`NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES`, default 30m), return-to path preservation, and store reset on sign out.
- **Phase 5 (Global Footer):** `frontend/src/config/site.ts` + compact/full `Footer` component on every route with Connect links, author attribution, build release version, and live `/api/ready` status indicator.
- **Phase 6 (Quality Gates & Re-Audit):** Verify `ruff`, backend `pytest`, frontend `tsc`/`lint`/`vitest`/`next build` (including `NEXT_OUTPUT=export`), Playwright E2E flows, `@axe-core/playwright` (`0` critical/serious violations), Lighthouse scores, and update this document with measured before/after scores and `docs/ui-audit/after/` screenshots.
