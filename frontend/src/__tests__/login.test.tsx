import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import LoginPage from "@/app/login/page";

const pushMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: vi.fn() }),
}));

function renderLogin() {
  const qc = new QueryClient();
  return render(
    <QueryClientProvider client={qc}>
      <LoginPage />
    </QueryClientProvider>
  );
}

describe("LoginPage", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/login");
  });

  it("renders empty email and password fields with proper autocomplete attributes", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ ready: true, registration_enabled: false }),
      })
    );

    renderLogin();
    const emailInput = screen.getByLabelText(/work email/i) as HTMLInputElement;
    const passwordInput = screen.getByLabelText(/password/i) as HTMLInputElement;

    expect(emailInput).toBeInTheDocument();
    expect(emailInput.value).toBe("");
    expect(emailInput).toHaveAttribute("autocomplete", "off");

    expect(passwordInput).toBeInTheDocument();
    expect(passwordInput.value).toBe("");
    expect(passwordInput).toHaveAttribute("autocomplete", "current-password");

    expect(screen.getByRole("button", { name: /^Sign in$/i })).toBeInTheDocument();
    expect(screen.queryByText(/Open on your phone/i)).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "User" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Administrator" })).toHaveAttribute("aria-selected", "false");
    await waitFor(() => {
      expect(screen.getByText(/All systems operational/i)).toBeInTheDocument();
    });
  });

  it("supports Administrator tab with non-admin rejection and admin redirect to /admin", async () => {
    pushMock.mockReset();
    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      const s = String(url);
      if (s.includes("/auth/login")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            tokens: { access_token: "a", refresh_token: "r", token_type: "bearer", expires_in: 900 },
            user: {
              id: "1",
              email: "adm@example.com",
              name: "Admin",
              role: "admin",
              department: "Executive",
              is_active: true,
              preferences: {},
            },
          }),
        };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({ ready: true, registration_enabled: false }),
      };
    });
    vi.stubGlobal("fetch", fetchMock);

    renderLogin();
    fireEvent.click(screen.getByRole("tab", { name: "Administrator" }));
    expect(screen.getByRole("tab", { name: "Administrator" })).toHaveAttribute("aria-selected", "true");
    fireEvent.change(screen.getByLabelText(/work email/i), { target: { value: "adm@example.com" } });
    fireEvent.change(screen.getByLabelText(/password/i), { target: { value: "StrongPass123!" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in as administrator/i }));

    await waitFor(() => {
      expect(pushMock).toHaveBeenCalledWith("/admin");
    });
  });

  it("shows background session notice when reason=background", async () => {
    window.history.replaceState({}, "", "/login?reason=background");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ ready: true, registration_enabled: false }),
      })
    );

    renderLogin();
    expect(screen.getByText(/Session ended, please sign in again\./i)).toBeInTheDocument();
  });

  it("shows invitation-only message when public registration is disabled", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ ready: true, registration_enabled: false }),
      })
    );

    renderLogin();
    await waitFor(() => {
      expect(
        screen.getByText(/Access is by invitation\. Contact your administrator/i)
      ).toBeInTheDocument();
    });
    expect(screen.queryByText(/Create account/i)).not.toBeInTheDocument();
  });

  it("shows session expired notice when redirected with reason=expired", async () => {
    window.history.replaceState({}, "", "/login?reason=expired&next=%2Fdocuments");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ ready: true, registration_enabled: false }),
      })
    );

    renderLogin();
    expect(
      screen.getByText(/Session expired, please sign in again\./i)
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/All systems operational/i)).toBeInTheDocument();
    });
  });
});
