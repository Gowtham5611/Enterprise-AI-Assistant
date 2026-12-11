/**
 * Central Design Tokens — Enterprise AI Knowledge & Research Assistant
 * 4px / 8px spatial grid, WCAG 2 AA contrast pairs, light + dark parity.
 */

export const BRAND = {
  name: "Enterprise AI",
  tagline: "Knowledge & Research Assistant",
  accentHex: "#2563eb",
  accentDarkHex: "#3b82f6",
  indigoHex: "#4f46e5",
} as const;

export const SPACING = {
  1: "4px",
  2: "8px",
  3: "12px",
  4: "16px",
  5: "20px",
  6: "24px",
  8: "32px",
  10: "40px",
  12: "48px",
  16: "64px",
} as const;

export const RADII = {
  sm: "6px",
  md: "8px",
  lg: "12px",
  xl: "16px",
  full: "9999px",
} as const;

export const TYPE_SCALE = {
  display: { size: "1.875rem", lineHeight: "2.25rem", weight: "700", tracking: "-0.025em" },
  h1: { size: "1.5rem", lineHeight: "2rem", weight: "700", tracking: "-0.02em" },
  h2: { size: "1.125rem", lineHeight: "1.625rem", weight: "600", tracking: "-0.015em" },
  h3: { size: "1rem", lineHeight: "1.5rem", weight: "600", tracking: "-0.01em" },
  body: { size: "0.875rem", lineHeight: "1.375rem", weight: "400" },
  caption: { size: "0.75rem", lineHeight: "1.125rem", weight: "500" },
  mono: { size: "0.8125rem", lineHeight: "1.25rem", weight: "400" },
} as const;

export const SEMANTIC_COLORS = {
  light: {
    background: "#f8fafc",
    surface: "#ffffff",
    surfaceMuted: "#f1f5f9",
    foreground: "#0f172a",
    mutedForeground: "#475569",
    border: "#e2e8f0",
    primary: "#2563eb",
    primaryForeground: "#ffffff",
    success: "#047857",
    warning: "#92400e",
    danger: "#b91c1c",
    info: "#1d4ed8",
  },
  dark: {
    background: "#090d16",
    surface: "#0f1623",
    surfaceMuted: "#172032",
    foreground: "#f1f5f9",
    mutedForeground: "#94a3b8",
    border: "#1e293b",
    primary: "#3b82f6",
    primaryForeground: "#ffffff",
    success: "#34d399",
    warning: "#fbbf24",
    danger: "#f87171",
    info: "#60a5fa",
  },
} as const;

export const ELEVATION = {
  sm: "0 1px 2px 0 rgb(15 23 42 / 0.04)",
  md: "0 4px 12px -2px rgb(15 23 42 / 0.06), 0 2px 4px -2px rgb(15 23 42 / 0.04)",
  lg: "0 12px 32px -4px rgb(15 23 42 / 0.10), 0 4px 12px -4px rgb(15 23 42 / 0.05)",
} as const;
