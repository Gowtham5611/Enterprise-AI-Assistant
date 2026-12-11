"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

export type ThemeMode = "system" | "light" | "dark";

interface ThemeState {
  mode: ThemeMode;
  setMode: (mode: ThemeMode) => void;
  toggle: (resolvedDark: boolean) => void;
}

/**
 * Persists only the visual theme preference (no user, account, or token data).
 */
export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      mode: "system",
      setMode: (mode) => set({ mode }),
      toggle: (resolvedDark) => set({ mode: resolvedDark ? "light" : "dark" }),
    }),
    {
      name: "enterprise-ai-theme",
    }
  )
);
