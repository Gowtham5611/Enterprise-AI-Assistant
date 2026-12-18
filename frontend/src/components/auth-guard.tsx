"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { authApi } from "@/lib/api";
import {
  AUTH_BROADCAST_CHANNEL,
  readHiddenAt,
  useAuthStore,
  writeHiddenAt,
} from "@/store/auth";
import type { UserRole } from "@/types/api";

interface AuthGuardProps {
  children: React.ReactNode;
  allowedRoles?: UserRole[];
}

export function getIdleTimeoutMs(): number {
  if (typeof window !== "undefined") {
    const override = (window as unknown as { __IDLE_TIMEOUT_MS__?: number }).__IDLE_TIMEOUT_MS__;
    if (typeof override === "number" && override > 0) {
      return override;
    }
  }
  const mins = Number(process.env.NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES || "30");
  return (Number.isFinite(mins) && mins > 0 ? mins : 30) * 60_000;
}

export function getBackgroundTimeoutMs(): number {
  if (typeof window !== "undefined") {
    const override = (window as unknown as { __BACKGROUND_TIMEOUT_MS__?: number })
      .__BACKGROUND_TIMEOUT_MS__;
    if (typeof override === "number" && override > 0) {
      return override;
    }
  }
  const mins = Number(process.env.NEXT_PUBLIC_BACKGROUND_TIMEOUT_MINUTES || "5");
  return (Number.isFinite(mins) && mins > 0 ? mins : 5) * 60_000;
}

export function getAbsoluteTimeoutMs(): number {
  if (typeof window !== "undefined") {
    const override = (window as unknown as { __ABSOLUTE_TIMEOUT_MS__?: number })
      .__ABSOLUTE_TIMEOUT_MS__;
    if (typeof override === "number" && override > 0) {
      return override;
    }
  }
  return 8 * 60 * 60_000;
}

export function AuthGuard({ children, allowedRoles }: AuthGuardProps) {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const reasonRef = React.useRef<"expired" | "background" | null>(null);
  const {
    user,
    accessToken,
    refreshToken,
    sessionStartedAt,
    lastActivityAt,
    hydrated,
    touchActivity,
    logout,
  } = useAuthStore();

  const buildLoginRedirect = React.useCallback(
    (reason: "expired" | "background" | null = null) => {
      const search = typeof window !== "undefined" ? window.location.search : "";
      const fullPath = `${pathname || "/dashboard"}${search}`;
      const params = new URLSearchParams();
      if (reason) params.set("reason", reason);
      if (fullPath && fullPath !== "/" && fullPath !== "/login" && fullPath !== "/register") {
        params.set("next", fullPath);
      }
      const qs = params.toString();
      return qs ? `/login?${qs}` : "/login";
    },
    [pathname]
  );

  const terminateSession = React.useCallback(
    (reason: "expired" | "background", broadcast = true) => {
      reasonRef.current = reason;
      const rt = useAuthStore.getState().refreshToken ?? refreshToken;
      if (rt) {
        void authApi.logout(rt).catch(() => null);
      }
      logout({ broadcast, reason });
      queryClient.clear();
      toast.error(
        reason === "background"
          ? "Session ended, please sign in again"
          : "Session expired, please sign in again"
      );
      router.replace(buildLoginRedirect(reason));
    },
    [refreshToken, logout, queryClient, router, buildLoginRedirect]
  );

  // Redirect unauthenticated or unauthorized users
  React.useEffect(() => {
    if (!hydrated) return;
    if (!accessToken || !user) {
      router.replace(buildLoginRedirect(reasonRef.current));
      return;
    }
    const hiddenAt = readHiddenAt();
    if (hiddenAt && Date.now() - hiddenAt > getBackgroundTimeoutMs()) {
      terminateSession("background");
      return;
    }
    writeHiddenAt(null);
    const started = useAuthStore.getState().sessionStartedAt ?? sessionStartedAt;
    if (started && Date.now() - started >= getAbsoluteTimeoutMs()) {
      terminateSession("expired");
      return;
    }
    if (allowedRoles && !allowedRoles.includes(user.role)) {
      router.replace("/dashboard");
    }
  }, [
    hydrated,
    accessToken,
    user,
    sessionStartedAt,
    allowedRoles,
    router,
    buildLoginRedirect,
    terminateSession,
  ]);

  // Activity, idle timeout, background abandonment timeout, 8h ceiling, and cross-tab sync
  React.useEffect(() => {
    if (!hydrated || !accessToken || !user) return;

    let lastPing = 0;
    const onActivity = () => {
      const now = Date.now();
      if (now - lastPing > 5_000) {
        lastPing = now;
        touchActivity();
      }
    };

    const events: Array<keyof WindowEventMap> = [
      "mousemove",
      "keydown",
      "click",
      "scroll",
      "touchstart",
    ];
    for (const ev of events) {
      window.addEventListener(ev, onActivity, { passive: true });
    }

    const evaluateSessionBounds = () => {
      const state = useAuthStore.getState();
      if (!state.accessToken) return;
      const now = Date.now();
      const hiddenAt = readHiddenAt();
      if (hiddenAt && now - hiddenAt > getBackgroundTimeoutMs()) {
        terminateSession("background");
        return;
      }
      const started = state.sessionStartedAt ?? sessionStartedAt;
      if (started && now - started >= getAbsoluteTimeoutMs()) {
        terminateSession("expired");
        return;
      }
      const latest = state.lastActivityAt || lastActivityAt;
      if (latest > 0 && now - latest >= getIdleTimeoutMs()) {
        terminateSession("expired");
      }
    };

    const checkIntervalMs = Math.min(
      15_000,
      Math.max(100, Math.floor(Math.min(getIdleTimeoutMs(), getAbsoluteTimeoutMs()) / 2))
    );
    const timer = window.setInterval(evaluateSessionBounds, checkIntervalMs);

    const onVisibilityChange = () => {
      if (document.visibilityState === "hidden") {
        writeHiddenAt(Date.now());
      } else if (document.visibilityState === "visible") {
        const hiddenAt = readHiddenAt();
        writeHiddenAt(null);
        if (hiddenAt && Date.now() - hiddenAt > getBackgroundTimeoutMs()) {
          terminateSession("background");
          return;
        }
        evaluateSessionBounds();
      }
    };

    const onPageHide = () => {
      writeHiddenAt(Date.now());
    };

    const onPageShow = () => {
      const hiddenAt = readHiddenAt();
      writeHiddenAt(null);
      if (hiddenAt && Date.now() - hiddenAt > getBackgroundTimeoutMs()) {
        terminateSession("background");
      }
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("pagehide", onPageHide);
    window.addEventListener("pageshow", onPageShow);

    let bc: BroadcastChannel | null = null;
    if (typeof BroadcastChannel !== "undefined") {
      try {
        bc = new BroadcastChannel(AUTH_BROADCAST_CHANNEL);
        bc.onmessage = (ev: MessageEvent<{ type?: string; reason?: "manual" | "expired" | "background" }>) => {
          if (ev.data?.type === "logout") {
            const syncReason =
              ev.data.reason === "background" || ev.data.reason === "expired"
                ? ev.data.reason
                : null;
            reasonRef.current = syncReason;
            logout({ broadcast: false });
            queryClient.clear();
            router.replace(buildLoginRedirect(syncReason));
          }
        };
      } catch {
        bc = null;
      }
    }

    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("pagehide", onPageHide);
      window.removeEventListener("pageshow", onPageShow);
      for (const ev of events) {
        window.removeEventListener(ev, onActivity);
      }
      bc?.close();
    };
  }, [
    hydrated,
    accessToken,
    user,
    sessionStartedAt,
    lastActivityAt,
    touchActivity,
    logout,
    queryClient,
    router,
    buildLoginRedirect,
    terminateSession,
  ]);

  if (!hydrated || !accessToken || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background">
        <div
          role="status"
          aria-label="Verifying session"
          className="h-8 w-8 animate-spin rounded-full border-4 border-primary border-t-transparent"
        />
      </div>
    );
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return null;
  }

  return <>{children}</>;
}
