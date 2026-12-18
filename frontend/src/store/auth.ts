"use client";

import { create } from "zustand";
import { createJSONStorage, persist, type StateStorage } from "zustand/middleware";
import type { TokenResponse, User } from "@/types/api";

export const AUTH_STORAGE_KEY = "enterprise-ai-auth";
export const AUTH_HIDDEN_AT_KEY = "enterprise-ai-hidden-at";
export const AUTH_BROADCAST_CHANNEL = "enterprise-ai-auth-sync";

export function postAuthBroadcast(type: "logout", reason: "manual" | "expired" | "background" = "manual"): void {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") return;
  try {
    const ch = new BroadcastChannel(AUTH_BROADCAST_CHANNEL);
    ch.postMessage({ type, reason, at: Date.now() });
    ch.close();
  } catch {
    // ignore BroadcastChannel failures in restricted contexts
  }
}

export function readHiddenAt(): number | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(AUTH_HIDDEN_AT_KEY);
    if (!raw) return null;
    const parsed = Number(raw);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  } catch {
    return null;
  }
}

export function writeHiddenAt(ts: number | null): void {
  if (typeof window === "undefined") return;
  try {
    if (ts === null) {
      window.sessionStorage.removeItem(AUTH_HIDDEN_AT_KEY);
    } else {
      window.sessionStorage.setItem(AUTH_HIDDEN_AT_KEY, String(ts));
    }
  } catch {
    // ignore storage errors
  }
}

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
    window.sessionStorage.removeItem(AUTH_HIDDEN_AT_KEY);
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
  sessionStartedAt: number | null;
  lastActivityAt: number;
  hydrated: boolean;
  setAuth: (user: User, tokens: TokenResponse) => void;
  setTokens: (tokens: TokenResponse) => void;
  setUser: (user: User) => void;
  touchActivity: () => void;
  setHydrated: (hydrated: boolean) => void;
  logout: (options?: { broadcast?: boolean; reason?: "manual" | "expired" | "background" }) => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      user: null,
      accessToken: null,
      refreshToken: null,
      sessionStartedAt: null,
      lastActivityAt: Date.now(),
      hydrated: false,
      setAuth: (user, tokens) => {
        writeHiddenAt(null);
        const now = Date.now();
        set({
          user,
          accessToken: tokens.access_token,
          refreshToken: tokens.refresh_token,
          sessionStartedAt: now,
          lastActivityAt: now,
        });
      },
      setTokens: (tokens) =>
        set((state) => ({
          accessToken: tokens.access_token,
          refreshToken: tokens.refresh_token,
          sessionStartedAt: state.sessionStartedAt ?? Date.now(),
          lastActivityAt: Date.now(),
        })),
      setUser: (user) => set({ user }),
      touchActivity: () => set({ lastActivityAt: Date.now() }),
      setHydrated: (hydrated) => set({ hydrated }),
      logout: (options) => {
        set({
          user: null,
          accessToken: null,
          refreshToken: null,
          sessionStartedAt: null,
          lastActivityAt: 0,
        });
        clearSessionArtifacts();
        if (options?.broadcast !== false) {
          postAuthBroadcast("logout", options?.reason ?? "manual");
        }
      },
    }),
    {
      name: AUTH_STORAGE_KEY,
      storage: createJSONStorage(() => safeSessionStorage),
      onRehydrateStorage: () => (state) => {
        state?.setHydrated(true);
      },
      partialize: (state) => ({
        user: state.user,
        accessToken: state.accessToken,
        refreshToken: state.refreshToken,
        sessionStartedAt: state.sessionStartedAt,
        lastActivityAt: state.lastActivityAt,
      }),
    }
  )
);
