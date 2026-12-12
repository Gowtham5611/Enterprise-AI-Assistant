"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { authApi } from "@/lib/api";
import { useAuthStore } from "@/store/auth";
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

export function AuthGuard({ children, allowedRoles }: AuthGuardProps) {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const expiredRef = React.useRef(false);
  const { user, accessToken, refreshToken, hydrated, lastActivityAt, touchActivity, logout } =
    useAuthStore();

  const buildLoginRedirect = React.useCallback(
    (expired = false) => {
      const search = typeof window !== "undefined" ? window.location.search : "";
      const fullPath = `${pathname || "/dashboard"}${search}`;
      const params = new URLSearchParams();
      if (expired) params.set("reason", "expired");
      if (fullPath && fullPath !== "/" && fullPath !== "/login" && fullPath !== "/register") {
        params.set("next", fullPath);
      }
      const qs = params.toString();
      return qs ? `/login?${qs}` : "/login";
    },
    [pathname]
  );

  // Redirect unauthenticated or unauthorized users
  React.useEffect(() => {
    if (!hydrated) return;
    if (!accessToken || !user) {
      router.replace(buildLoginRedirect(expiredRef.current));
      return;
    }
    if (allowedRoles && !allowedRoles.includes(user.role)) {
      router.replace("/dashboard");
    }
  }, [hydrated, accessToken, user, allowedRoles, router, buildLoginRedirect]);

  // Activity tracker + idle timeout enforcement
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

    const expireIfIdle = () => {
      const timeoutMs = getIdleTimeoutMs();
      const latest = useAuthStore.getState().lastActivityAt || lastActivityAt;
      if (latest > 0 && Date.now() - latest >= timeoutMs) {
        expiredRef.current = true;
        void authApi.logout(refreshToken).catch(() => null);
        logout();
        queryClient.clear();
        toast.error("Session expired, please sign in again");
        router.replace(buildLoginRedirect(true));
      }
    };

    const checkIntervalMs = Math.min(15_000, Math.max(100, Math.floor(getIdleTimeoutMs() / 2)));
    const timer = window.setInterval(expireIfIdle, checkIntervalMs);

    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        expireIfIdle();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      for (const ev of events) {
        window.removeEventListener(ev, onActivity);
      }
    };
  }, [
    hydrated,
    accessToken,
    user,
    refreshToken,
    lastActivityAt,
    touchActivity,
    logout,
    queryClient,
    router,
    buildLoginRedirect,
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
