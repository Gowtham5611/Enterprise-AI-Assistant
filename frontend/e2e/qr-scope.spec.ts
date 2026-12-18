import { expect, test, type Page } from "@playwright/test";

async function seedMockSession(page: Page) {
  await page.route("**/api/v1/**", async (route) => {
    const url = route.request().url();
    if (url.includes("/auth/config")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ registration_enabled: true, registration_mode: "open" }),
      });
    }
    if (url.includes("/auth/me")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: "u-admin",
          email: "admin-test@example.org",
          full_name: "Admin Reviewer",
          role: "admin",
          department: "Engineering",
          status: "active",
        }),
      });
    }
    if (url.includes("/documents")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              id: "doc-1",
              filename: "architecture.pdf",
              mime: "application/pdf",
              size_bytes: 102400,
              status: "indexed",
              visibility: "company",
              department: "Engineering",
              allowed_roles: [],
              folder: "/",
              tags: [],
              page_count: 5,
              created_at: new Date().toISOString(),
            },
          ],
          total: 1,
          page: 1,
          page_size: 20,
        }),
      });
    }
    if (url.includes("/chat/conversations")) {
      return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
    }
    if (url.includes("/admin/analytics") || url.includes("/analytics/overview") || url.includes("/admin/usage")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          total_documents: 1,
          indexed_documents: 1,
          total_questions: 0,
          total_conversations: 0,
          total_messages: 0,
          average_latency_ms: 420,
          processing_queue: [],
          recent_activity: [],
          top_documents: [],
          usage_by_day: [],
        }),
      });
    }
    if (url.includes("/jobs") || url.includes("/admin/")) {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ items: [], total: 0 }),
      });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
  });

  await page.addInitScript(() => {
    const now = Date.now();
    const state = {
      state: {
        accessToken: "mock-access-token",
        refreshToken: "mock-refresh-token",
        sessionStartedAt: now,
        lastActivityAt: now,
        user: {
          id: "u-admin",
          email: "admin-test@example.org",
          name: "Admin Reviewer",
          role: "admin",
          department: "Engineering",
        },
      },
      version: 0,
    };
    window.sessionStorage.setItem("enterprise-ai-auth", JSON.stringify(state));
  });
}

test.describe("QR UI restriction", () => {
  test("absent on /login and /register", async ({ page }) => {
    await page.route("**/api/v1/auth/config", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ registration_enabled: true, registration_mode: "open" }),
      });
    });

    for (const route of ["/login", "/register"]) {
      await page.goto(route);
      await expect(page.locator("body")).not.toContainText(/Open on your phone/i);
      await expect(page.getByRole("button", { name: /scan qr/i })).toHaveCount(0);
    }
  });

  test("present only on /chat and /documents and absent on all other authenticated routes", async ({
    page,
  }) => {
    await seedMockSession(page);

    // Allowed routes: /chat and /documents
    await page.goto("/chat");
    await expect(page.getByTestId("chat-scan-qr")).toBeVisible();
    await page.keyboard.press("Control+k");
    await expect(page.getByText("Scan QR Code")).toBeVisible();
    await page.keyboard.press("Escape");

    await page.goto("/documents");
    await expect(page.getByTestId("documents-scan-qr")).toBeVisible();
    await page.keyboard.press("Control+k");
    await expect(page.getByText("Scan QR Code")).toBeVisible();
    await page.keyboard.press("Escape");

    // Disallowed routes
    const disallowed = ["/dashboard", "/research", "/agents", "/settings", "/admin/users"];
    for (const route of disallowed) {
      await page.goto(route);
      await expect(page.getByRole("button", { name: /scan qr/i })).toHaveCount(0);
      await expect(page.getByRole("button", { name: /share qr/i })).toHaveCount(0);
      await page.keyboard.press("Control+k");
      await expect(page.getByText("Scan QR Code")).toHaveCount(0);
      await page.keyboard.press("Escape");
    }
  });
});
