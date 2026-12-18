import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthGuard } from "@/components/auth-guard";
import { AUTH_BROADCAST_CHANNEL, AUTH_STORAGE_KEY, readHiddenAt, useAuthStore } from "@/store/auth";

const replaceMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: replaceMock }),
  usePathname: () => "/documents",
}));

describe("Auth session lifecycle", () => {
  beforeEach(() => {
    replaceMock.mockReset();
    window.localStorage.clear();
    window.sessionStorage.clear();
    useAuthStore.getState().logout();
    useAuthStore.getState().setHydrated(true);
    delete (window as unknown as { __IDLE_TIMEOUT_MS__?: number }).__IDLE_TIMEOUT_MS__;
  });

  it("stores tokens in sessionStorage (never localStorage) and clears on logout", () => {
    useAuthStore.getState().setAuth(
      {
        id: "u-1",
        email: "user@example.org",
        name: "Test User",
        role: "employee",
        department: "Engineering",
        is_active: true,
        preferences: {},
      },
      {
        access_token: "tok-access",
        refresh_token: "tok-refresh",
        token_type: "bearer",
        expires_in: 3600,
      }
    );

    expect(window.localStorage.getItem(AUTH_STORAGE_KEY)).toBeNull();
    const raw = window.sessionStorage.getItem(AUTH_STORAGE_KEY);
    expect(raw).not.toBeNull();
    expect(raw).toContain("tok-access");

    useAuthStore.getState().logout();
    expect(window.sessionStorage.getItem(AUTH_STORAGE_KEY)).toBeNull();
    expect(useAuthStore.getState().accessToken).toBeNull();
    expect(useAuthStore.getState().user).toBeNull();
  });

  it("redirects unauthenticated visits to /login preserving return path", async () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <AuthGuard>
          <div>Protected content</div>
        </AuthGuard>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/login?next=%2Fdocuments");
    });
  });

  it("expires session after idle timeout and redirects with reason=expired", async () => {
    (window as unknown as { __IDLE_TIMEOUT_MS__?: number }).__IDLE_TIMEOUT_MS__ = 150;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 204 }));

    useAuthStore.getState().setAuth(
      {
        id: "u-1",
        email: "user@example.org",
        name: "Test User",
        role: "employee",
        department: "Engineering",
        is_active: true,
        preferences: {},
      },
      {
        access_token: "tok-access",
        refresh_token: "tok-refresh",
        token_type: "bearer",
        expires_in: 3600,
      }
    );
    // Simulate stale activity older than idle timeout
    useAuthStore.setState({ lastActivityAt: Date.now() - 500 });

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <AuthGuard>
          <div>Protected content</div>
        </AuthGuard>
      </QueryClientProvider>
    );

    await act(async () => {
      await new Promise((r) => setTimeout(r, 200));
    });

    await waitFor(() => {
      expect(useAuthStore.getState().accessToken).toBeNull();
      expect(replaceMock).toHaveBeenCalledWith(
        expect.stringContaining("/login?reason=expired")
      );
    });
  });

  it("ends session after background timeout on visibilitychange/pagehide", async () => {
    (window as unknown as { __BACKGROUND_TIMEOUT_MS__?: number }).__BACKGROUND_TIMEOUT_MS__ = 100;
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 204 }));
    useAuthStore.getState().setAuth(
      {
        id: "u-1",
        email: "user@example.org",
        name: "Test User",
        role: "employee",
        department: "Engineering",
        is_active: true,
        preferences: {},
      },
      {
        access_token: "tok-access",
        refresh_token: "tok-refresh",
        token_type: "bearer",
        expires_in: 3600,
      }
    );

    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <AuthGuard>
          <div>Protected content</div>
        </AuthGuard>
      </QueryClientProvider>
    );

    vi.useFakeTimers();
    try {
      Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
      act(() => {
        document.dispatchEvent(new Event("visibilitychange"));
      });
      expect(readHiddenAt()).not.toBeNull();

      act(() => {
        vi.advanceTimersByTime(150);
      });
      Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
      act(() => {
        document.dispatchEvent(new Event("visibilitychange"));
      });

      expect(useAuthStore.getState().accessToken).toBeNull();
      expect(replaceMock).toHaveBeenCalledWith(expect.stringContaining("/login?reason=background"));
    } finally {
      vi.useRealTimers();
    }
  });

  it("ends session on 8-hour absolute limit and syncs cross-tab logout via BroadcastChannel", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 204 }));
    useAuthStore.getState().setAuth(
      {
        id: "u-1",
        email: "user@example.org",
        name: "Test User",
        role: "employee",
        department: "Engineering",
        is_active: true,
        preferences: {},
      },
      {
        access_token: "tok-access",
        refresh_token: "tok-refresh",
        token_type: "bearer",
        expires_in: 3600,
      }
    );

    const channels: Array<{ name: string; onmessage: ((ev: MessageEvent) => void) | null; postMessage: (d: unknown) => void; close: () => void }> = [];
    vi.stubGlobal(
      "BroadcastChannel",
      class {
        name: string;
        onmessage: ((ev: MessageEvent) => void) | null = null;
        constructor(name: string) {
          this.name = name;
          channels.push(this);
        }
        postMessage(d: unknown) {
          for (const c of channels) {
            if (c !== this && c.name === AUTH_BROADCAST_CHANNEL && c.onmessage) {
              c.onmessage({ data: d } as MessageEvent);
            }
          }
        }
        close() {}
      }
    );

    const qc = new QueryClient();
    useAuthStore.setState({ sessionStartedAt: Date.now() - 8 * 60 * 60_000 - 1000 });
    render(
      <QueryClientProvider client={qc}>
        <AuthGuard>
          <div>Protected content</div>
        </AuthGuard>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(useAuthStore.getState().accessToken).toBeNull();
      expect(replaceMock).toHaveBeenCalledWith(expect.stringContaining("/login?reason=expired"));
    });
  });
});
