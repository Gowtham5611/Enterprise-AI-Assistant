# Design System — Enterprise AI Knowledge & Research Assistant

This design system establishes consistent visual tokens, typography, accessible UI primitives, and global navigation across desktop (`1440px`), tablet (`834px`), and mobile (`390px` / `360px+`) viewports.

---

## 1. Brand Identity & Assets
- **Logo & Wordmark:** `frontend/src/components/ui/brand-logo.tsx` (`BrandMark`, `BrandLogo`)
- **Favicons & Social Preview:** Self-hosted in `frontend/public/` (`favicon.svg`, `favicon.ico`, `og-preview.png`)
- **Zero External Runtime Requests:** All fonts (`Inter`, `JetBrains Mono` via `next/font/google`) and images are bundled at build time so strict CSP headers remain intact.

---

## 2. Color Tokens & Themes

Defined via semantic CSS variables in `frontend/src/app/globals.css`, mapped in `frontend/tailwind.config.ts`, and exported programmatically in `frontend/src/design/tokens.ts`.

| Token | Light Mode | Dark Mode | Purpose |
|---|---|---|---|
| `--background` | `#f8fafc` (Cool Slate Canvas) | `#090d16` (Obsidian Slate) | App background surface |
| `--card` | `#ffffff` | `#0f1623` | Elevated panel / card surface |
| `--primary` | `#2563eb` (Enterprise Cobalt) | `#3b82f6` | Primary actions & active navigation |
| `--foreground` | `#0f172a` | `#f1f5f9` | Primary readable text (`>= 12:1`) |
| `--muted-foreground` | `#475569` | `#94a3b8` | Secondary copy (`>= 4.5:1` AA contrast) |
| `--success` / `--warning` / `--destructive` | Emerald-800 / Amber-900 / Red-800 | Emerald-200 / Amber-200 / Red-200 | Semantic status & feedback badges |

### Theme Persistence
- Managed by `useThemeStore` (`frontend/src/store/theme.ts`) under `enterprise-ai-theme` (`system` | `light` | `dark`).
- Follows OS `prefers-color-scheme` by default and persists **only** the visual theme preference.

---

## 3. Typography & Spatial Grid
- **UI Font:** `Inter` (`--font-sans`) with tabular OpenType features where applicable.
- **Code / Monospace Font:** `JetBrains Mono` (`--font-mono`) for latency figures, hashes, IDs, and key shortcuts.
- **Grid:** 4 px / 8 px spacing scale; consistent max-width workspace container (`max-w-7xl`).
- **Motion & Accessibility:** Global `:focus-visible` ring styling and `@media (prefers-reduced-motion: reduce)` override.

---

## 4. UI Primitives (`frontend/src/components/ui/`)
- **Actions & Inputs:** `Button` (variants + `loading` state), `Input`, `Textarea`, `Select` (explicit label & ARIA error linkage).
- **Layout & Navigation:** `Card`, `PageHeader` (breadcrumbs + `<h1>`), `Breadcrumbs`, `Tabs`, `Pagination`, `Drawer`, `Dialog`, `DropdownMenu`.
- **Feedback & Data:** `Badge`, `StatusChip` (animated dot for in-flight pipeline states), `Table` (horizontal scroll container), `Progress`, `Skeleton` (`CardSkeleton`, `TableSkeleton`), `EmptyState`, `Spinner`, `Tooltip`, `Avatar`, `toast`.

---

## 5. Global Shell & Error Boundaries
- **App Shell (`frontend/src/components/app-shell.tsx`):**
  - Collapsible desktop sidebar rail + responsive mobile drawer.
  - Sticky top header bar with `Ctrl/Cmd+K` **Command Palette** (`command-palette.tsx`), `ThemeToggle`, and account menu.
  - Unique semantic landmarks (`<aside>`, `<nav>`, `<main id="main-content">`) and Skip-to-Content link.
- **Resilience:** `frontend/src/components/error-boundary.tsx`, `frontend/src/app/error.tsx`, and branded `frontend/src/app/not-found.tsx`.
