"use client";

import { create } from "zustand";
import { createJSONStorage, persist, type StateStorage } from "zustand/middleware";
import type { TokenResponse, User } from "@/types/api";

export const AUTH_STORAGE_KEY = "enterprise-ai-auth";

const safeSessionStorage: StateStorage = {
  getItem: (name) => {
    if (typeof window === "undefined") return null;
    try {
      // Purge any legacy cross-session localStorage auth entry from older builds
      window.localStorage.removeItem(name);
      return window.sessionStorage.getItem(name);
    } catch {
      return null;
    }
  },
  setItem: (name, value) => {
    if (typeof window === "undefined") return;
    try {
      window.sessionStorage.setItem(name, value);
    } catch {
      // ignore storage errors
    }
  },
  removeItem: (name) => {
    if (typeof window === "undefined") return;
    try {
      window.sessionStorage.removeItem(name);
      window.localStorage.removeItem(name);
    } catch {
      // ignore storage errors
    }
  },
};

export function clearSessionArtifacts(): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(AUTH_STORAGE_KEY);
    window.localStorage.removeItem(AUTH_STORAGE_KEY);
    const keysToRemove: string[] = [];
    for (let i = 0; i < window.sessionStorage.length; i++) {
      const k = window.sessionStorage.key(i);
      if (k && k.startsWith("chat_mode_")) {
        keysToRemove.push(k);
      }
    }
    for (const k of keysToRemove) {
      window.sessionStorage.removeItem(k);
    }
  } catch {
    // ignore storage errors
  }
}

interface AuthState {
  user: User | null;
  accessToken: string | null;
  refreshToken: string | null;
  lastActivityAt: number;
  hydrated: boolean;
  setAuth: (user: User, tokens: TokenResponse) => void;
  setTokens: (tokens: TokenResponse) => void;
  setUser: (user: User) => void;
  touchActivity: () => void;
  setHydrated: (hydrated: boolean) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      user: null,
      accessToken: null,
      refreshToken: null,
      lastActivityAt: Date.now(),
      hydrated: false,
      setAuth: (user, tokens) =>
        set({
          user,
          accessToken: tokens.access_token,
          refreshToken: tokens.refresh_token,
          lastActivityAt: Date.now(),
        }),
      setTokens: (tokens) =>
        set({
          accessToken: tokens.access_token,
          refreshToken: tokens.refresh_token,
          lastActivityAt: Date.now(),
        }),
      setUser: (user) => set({ user }),
      touchActivity: () => set({ lastActivityAt: Date.now() }),
      setHydrated: (hydrated) => set({ hydrated }),
      logout: () => {
        set({
          user: null,
          accessToken: null,
          refreshToken: null,
          lastActivityAt: 0,
        });
        clearSessionArtifacts();
      },
    }),
    {
      name: AUTH_STORAGE_KEY,
      storage: createJSONStorage(() => safeSessionStorage),
      partialize: (state) => ({
        user: state.user,
        accessToken: state.accessToken,
        refreshToken: state.refreshToken,
        lastActivityAt: state.lastActivityAt,
      }),
      onRehydrateStorage: () => (state) => {
        state?.setHydrated(true);
      },
    }
  )
);
