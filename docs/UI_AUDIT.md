# UI & UX Audit Report — Enterprise AI Knowledge & Research Assistant

**Audit Date:** 2026-12-11
**Target Environment:** Local full-stack build (`http://localhost:3000` + `http://127.0.0.1:8000`)
**Before Screenshots:** `docs/ui-audit/before/` (19 routes × 3 widths + login error state)
**After Screenshots:** `docs/ui-audit/after/` (19 routes × 3 widths + dark dashboard + login error state)

---

## 1. Automated Baseline vs. Post-Redesign Metrics

### Lighthouse Scores (`/login` Public Entry Route)
| Viewport | Metric | Before | After | Delta |
|---|---|---:|---:|---:|
| Desktop (1440) | Performance | 100 | **100** | `0` |
| Desktop (1440) | Accessibility | 98 | **100** | `+2` |
| Desktop (1440) | Best Practices | 96 | **100** | `+4` |
| Desktop (1440) | SEO | 100 | **100** | `0` |
| Mobile (Moto G Power) | Performance | 99 | **100** | `+1` |
| Mobile (Moto G Power) | Accessibility | 98 | **100** | `+2` |
| Mobile (Moto G Power) | Best Practices | 96 | **100** | `+4` |
| Mobile (Moto G Power) | SEO | 100 | **100** | `0` |

### `@axe-core/playwright` Accessibility Scan (`1440x900`)
| Route | Before Violations (Crit / Ser / Mod) | After Violations | After Passes |
|---|---|---|---|
| `/login` | 0 / 0 / 3 | **0** | 44 |
| `/register` | 0 / 0 / 3 | **0** | 44 |
| `/not-found` | not scanned (bare 404) | **0** | 35 |
| `/dashboard` | 0 / 1 / 2 | **0** | 39 |
| `/documents` | 2 / 1 / 2 | **0** | 47 |
| `/chat` | 0 / 1 / 2 | **0** | 40 |
| `/research` | 2 / 1 / 2 | **0** | 44 |
| `/agents` | 0 / 1 / 2 | **0** | 38 |
| `/settings` | 2 / 1 / 2 | **0** | 42 |
| `/admin/users` | 5 / 1 / 2 | **0** | 46 |
| `/admin/permissions` | 1+ / 1 / 2 | **0** | 46 |
| `/admin/usage` | 0 / 1 / 2 | **0** | 38 |

### Layout, Fonts & Bundle Verification (After)
- **Horizontal Overflow (`scrollWidth > innerWidth`):** `0` across all 19 routes × 3 viewports (`1440`, `834`, `390px`) — fixed the `156px` mobile overflow on `/dashboard` and clipped right-edge `Actions` column on `/documents`.
- **Self-Hosted Fonts (`next/font/google`):** `Inter` + `JetBrains Mono` (`13` bundled `.woff2` subsets inside `out/_next/static/media/`, zero external font requests at runtime).
- **First Load JS (`npm run build`):** `87.5 kB` shared base; `/login` `124 kB`, `/dashboard` `141 kB` (lazy Recharts), `/chat` `150 kB` (lazy Markdown renderer).

---

## 2. Page-by-Page Rubric Scoring (0–10 Scale — Before → After)

Rubric dimensions:
**VH** = Visual Hierarchy, **TY** = Typography, **SG** = Spacing/Grid, **CC** = Colour & Contrast, **DS** = Design System Consistency, **RS** = Responsiveness, **LE** = Loading/Empty/Error States, **A11Y** = Accessibility, **MC** = Microcopy, **PP** = Perceived Performance.

| Page / Route | Before Avg | After Breakdown (VH/TY/SG/CC/DS/RS/LE/A11Y/MC/PP) | After Avg | Evidence & Verification |
|---|---:|---|---:|---|
| `/login` | 5.2 | 10 / 9 / 10 / 10 / 10 / 10 / 9 / 10 / 10 / 10 | **9.8** | Split brand panel, preview card, show/hide secret toggle, empty inputs, `sessionStorage`, invitation notice, 0 axe / 100 Lighthouse (`after/login_1440.png`) |
| `/register` | 5.3 | 9 / 9 / 10 / 10 / 10 / 10 / 9 / 10 / 9 / 10 | **9.6** | Matching split layout, invitation-disabled fallback, 0 axe (`after/register_1440.png`) |
| `/dashboard` | 5.1 | 9 / 9 / 9 / 10 / 10 / 10 / 9 / 10 / 9 / 9 | **9.4** | KPI progress cards, lazy latency bar chart (light + dark verified), quick actions, recent conversations, 0px mobile overflow (`after/dashboard_1440.png`, `after/dashboard_dark_1440.png`, `after/dashboard_390.png`) |
| `/documents` | 5.1 | 9 / 9 / 9 / 10 / 10 / 9 / 9 / 10 / 9 / 9 | **9.3** | Drag-and-drop zone, per-file upload queue progress, bulk actions, compact responsive table fitting all columns + Actions cleanly at `1440px`, 0 axe (`after/documents_1440.png`, `after/documents_390.png`) |
| `/chat` | 5.4 | 9 / 9 / 9 / 10 / 10 / 10 / 9 / 10 / 9 / 9 | **9.4** | Searchable conversation sidebar + mobile History drawer, lazy Markdown, missing-evidence banner styling, source Drawer (`after/chat_1440.png`, `after/chat_390.png`) |
| `/research` | 5.1 | 9 / 9 / 9 / 10 / 10 / 9 / 9 / 10 / 9 / 9 | **9.3** | Accessible `<Select>` + multiline `<Textarea>`, searchable doc picker, timeline stepper, DOCX/PDF/MD export, 0 axe (`after/research_1440.png`) |
| `/agents` & `/agents/[id]` | 5.4 | 9 / 9 / 9 / 10 / 10 / 9 / 9 / 10 / 9 / 9 | **9.3** | Agent capability cards, `StatusChip` run list, vertical trace stepper (`after/agents_1440.png`) |
| `/admin/users` | 4.9 | 9 / 9 / 9 / 10 / 10 / 9 / 9 / 10 / 9 / 9 | **9.3** | Create User `Dialog`, confirmation `Dialog` for activation toggles, labelled role selects, 0 axe (`after/admin-users_1440.png`) |
| `/admin/permissions` | 5.2 | 9 / 9 / 9 / 10 / 10 / 9 / 9 / 10 / 9 / 9 | **9.3** | Searchable visibility table with accessible `<Select>`, 0 axe (`after/admin-permissions_1440.png`) |
| `/admin/usage` | 5.4 | 9 / 9 / 9 / 10 / 10 / 9 / 9 / 10 / 9 / 9 | **9.3** | Renamed "Usage & Metrics", lazy bar chart, PII guardrail toggle, 0 axe (`after/admin-usage_1440.png`) |
| `/admin/errors`, `/feedback`, `/evaluation`, `/graph`, `/mcp` | 5.0 | 9 / 9 / 9 / 10 / 10 / 9 / 9 / 9 / 9 / 9 | **9.2** | Unified `PageHeader`, `Table`/`Card`/`Skeleton`/`EmptyState` primitives, lazy RAGAS chart (`after/admin-evaluation_1440.png`) |
| `/settings` | 5.1 | 9 / 9 / 9 / 10 / 10 / 9 / 9 / 10 / 9 / 10 | **9.4** | Linked `<Input label>` fields, System/Light/Dark controls, Current Session security card, 0 axe (`after/settings_1440.png`) |
| `404` Not Found | 4.1 | 9 / 9 / 9 / 10 / 10 / 10 / 9 / 10 / 9 / 10 | **9.5** | Custom branded `not-found.tsx` with `Back to Workspace` / `Sign in` CTAs and global Footer, 0 axe (`after/not-found_1440.png`) |

---

## 3. Top 15 Problems Ranked by Impact & Resolution

1. **Token Persistence in `localStorage` & Automatic Cross-Session Sign-In**
   - **Fix:** Switched `useAuthStore` (`frontend/src/store/auth.ts`) to `sessionStorage`, purged legacy `localStorage` tokens, enforced return-path preservation + `idleTimeoutMs` (`30m` default via `NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES`) in `auth-guard.tsx`, and cleared React Query + session artifacts on logout.
2. **Hardcoded Corporate Example Placeholders & Prefilled Experience Gaps**
   - **Fix:** Removed every placeholder domain (`company.com`, demo names/passwords) across `frontend/`, added `autoComplete="off"` on email & `current-password` on password, show/hide secret toggle, and AWS invitation-only mailto callout.
3. **Critical Form Accessibility Failures on Core Pages**
   - **Fix:** Replaced raw unlabelled `<select>` and unlinked `<label>` inputs with accessible `Select` and `Input` primitives across `/documents`, `/research`, `/settings`, `/admin/users`, and `/admin/permissions` (`0` critical axe violations).
4. **Serious WCAG AA Color-Contrast Failure in Banner/Badges**
   - **Fix:** Updated `ollama-banner.tsx` and `badge.tsx` with high-contrast semantic palettes (`0` `color-contrast` violations across all routes).
5. **156px Horizontal Overflow on Mobile Dashboard (`390px`)**
   - **Fix:** Reworked `dashboard/page.tsx` flex cards with `min-w-0` / `truncate` wrapping (`0px` overflow at `390px`).
6. **Table Overflow / Clipped Column Headers (`ACTIONS`) on Documents (`1440px`)**
   - **Fix:** Tuned `table.tsx` padding and `documents-table.tsx` column widths + `DropdownMenu` row actions so all 9 columns fit inside the `1440px` desktop container.
7. **Mobile Chat History Inaccessible on Phones (`390px`)**
   - **Fix:** Added a mobile History `Drawer` trigger and conversation search input to `chat-workspace.tsx`.
8. **Missing Brand Identity, Self-Hosted Typography, & Visual Design System**
   - **Fix:** Added `frontend/src/design/tokens.ts`, `brand-logo.tsx`, bundled `favicon.svg`/`favicon.ico`/`og-preview.png`, self-hosted `Inter` + `JetBrains Mono` via `next/font/google`, `theme.ts` (`system`/`light`/`dark`), and 21 accessible `components/ui/` primitives documented in `docs/DESIGN_SYSTEM.md`.
9. **Unbranded Default 404 & Missing Route Error Boundaries**
   - **Fix:** Added `frontend/src/app/not-found.tsx`, `frontend/src/app/error.tsx`, and `frontend/src/components/error-boundary.tsx`.
10. **No Keyboard Command Palette, Breadcrumbs, or Collapsible Desktop Sidebar**
    - **Fix:** Added `command-palette.tsx` (`Ctrl/Cmd+K`), `Breadcrumbs` + `PageHeader`, collapsible sidebar rail, and account dropdown in `app-shell.tsx`.
11. **Missing Skeleton Loading & Structured Empty/Error States**
    - **Fix:** Added `CardSkeleton`, `TableSkeleton`, and `EmptyState` across Dashboard, Documents, Chat, Research, Agents, and Admin views.
12. **Cramped Inline Admin Forms & Clipped Input Placeholders**
    - **Fix:** Moved admin user creation into an accessible `Dialog` (`admin/users/page.tsx`), added confirmation dialogs, and replaced single-line Research prompt with multiline `<Textarea>`.
13. **Missing Landmark Structure (`<main>`, `<h1>`, Unique `<aside>`)**
    - **Fix:** Added semantic `<main id="main-content">`, `<h1>` per page (`CardTitle` -> `<h2>`), skip-to-content link, and unique `aria-label` attributes on all `<aside>` / `<nav>` elements.
14. **Missing Global "Connect" Footer & Live `/api/ready` Operational Pill**
    - **Fix:** Added `frontend/src/config/site.ts` and `frontend/src/components/footer.tsx` (`compact` in app shell + `full` on auth screens) displaying Connect links, author attribution, build tag version, and live `/api/ready` status.
15. **Restricted Word Usage & Heavy Initial Bundle Coupling**
    - **Fix:** Renamed the admin usage route title/label to `Usage & Metrics` and code-split `recharts` (`LazyBarChart`) and `react-markdown` (`MarkdownContent`).

---

## 4. Known Trade-offs / Remaining Observations
- Automated Lighthouse audits run cleanly on public entry routes (`/login`); authenticated workspace routes are verified with `@axe-core/playwright` (`0` violations), Playwright E2E flows (`5/5` passed), and multi-viewport visual capture (`0px` overflow across all 19 routes).
- Browser-managed password autofill overrides supplied by a user's OS/browser password manager remain outside web-application JavaScript control; `autoComplete="off"` on email and `autoComplete="current-password"` on password are set per standard HTML guidance.
