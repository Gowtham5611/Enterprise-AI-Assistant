import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import LoginPage from "@/app/login/page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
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

    expect(screen.getByRole("button", { name: /sign in/i })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/All systems operational/i)).toBeInTheDocument();
    });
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
