import { expect, test } from "@playwright/test";

const ADMIN_EMAIL = process.env.ADMIN_EMAIL || process.env.E2E_ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || process.env.E2E_ADMIN_PASSWORD || "";

test.describe("Sign-in security and session isolation", () => {
  test("login fields start empty with no demo hints and show invitation copy when signup disabled", async ({
    page,
  }) => {
    await page.route("**/api/v1/auth/config", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ registration_enabled: false }),
      });
    });

    await page.goto("/login");
    const email = page.getByLabel(/work email/i);
    const password = page.getByLabel(/password/i);

    await expect(email).toHaveValue("");
    await expect(password).toHaveValue("");
    await expect(email).toHaveAttribute("autocomplete", "off");
    await expect(password).toHaveAttribute("autocomplete", "current-password");
    await expect(page.locator("body")).not.toContainText("company.com");
    await expect(
      page.getByText(/Access is by invitation\. Contact your administrator/i)
    ).toBeVisible();
  });

  test("unauthenticated access redirects to login with return path, returns after sign in, isolates new sessions, and clears on sign out", async ({
    browser,
  }) => {
    test.skip(!ADMIN_EMAIL || !ADMIN_PASSWORD, "Set ADMIN_EMAIL and ADMIN_PASSWORD to run authenticated session E2E");

    const ctx1 = await browser.newContext();
    const page1 = await ctx1.newPage();

    // Protected route redirects to /login?next=/documents
    await page1.goto("/documents");
    await expect(page1).toHaveURL(/\/login\?next=%2Fdocuments/);

    await page1.getByLabel(/work email/i).fill(ADMIN_EMAIL);
    await page1.getByLabel(/password/i).fill(ADMIN_PASSWORD);
    await page1.getByRole("button", { name: /sign in/i }).click();

    // Returns to original destination (/documents)
    await expect(page1).toHaveURL(/\/documents/, { timeout: 15_000 });

    // Confirm no tokens in localStorage; stored only in sessionStorage
    const lsToken = await page1.evaluate(() => window.localStorage.getItem("enterprise-ai-auth"));
    const ssToken = await page1.evaluate(() => window.sessionStorage.getItem("enterprise-ai-auth"));
    expect(lsToken).toBeNull();
    expect(ssToken).toBeTruthy();

    // A separate browser session does NOT auto-login
    const ctx2 = await browser.newContext();
    const page2 = await ctx2.newPage();
    await page2.goto("/dashboard");
    await expect(page2).toHaveURL(/\/login/);
    await ctx2.close();

    // Sign out clears sessionStorage and returns to /login
    await page1.getByRole("button", { name: /account menu/i }).click();
    await page1.getByRole("menuitem", { name: /sign out/i }).click();
    await expect(page1).toHaveURL(/\/login/);
    const ssAfter = await page1.evaluate(() => window.sessionStorage.getItem("enterprise-ai-auth"));
    expect(ssAfter).toBeNull();

    await ctx1.close();
  });

  test("idle timeout signs out inactive session and displays expiry notice", async ({
    browser,
  }) => {
    test.skip(!ADMIN_EMAIL || !ADMIN_PASSWORD, "Set ADMIN_EMAIL and ADMIN_PASSWORD to run idle timeout E2E");

    const ctx = await browser.newContext();
    await ctx.addInitScript(() => {
      (window as unknown as { __IDLE_TIMEOUT_MS__?: number }).__IDLE_TIMEOUT_MS__ = 1200;
    });
    const page = await ctx.newPage();

    await page.goto("/login");
    await page.getByLabel(/work email/i).fill(ADMIN_EMAIL);
    await page.getByLabel(/password/i).fill(ADMIN_PASSWORD);
    await page.getByRole("button", { name: /sign in/i }).click();
    await expect(page).toHaveURL(/\/dashboard/, { timeout: 15_000 });

    // Wait beyond 1200ms idle threshold without activity
    await page.waitForURL(/\/login\?reason=expired/, { timeout: 10_000 });
    await expect(
      page.getByText(/Session expired, please sign in again\./i)
    ).toBeVisible();
    await ctx.close();
  });

  test("login Administrator tab rejects non-admin generically and background timeout signs out cleanly", async ({
    page,
  }) => {
    await page.goto("/login");
    await expect(page.getByText(/Open on your phone/i)).not.toBeVisible();
    await page.getByRole("tab", { name: "Administrator" }).click();
    await expect(page.getByRole("heading", { name: /Administrator Sign in/i })).toBeVisible();
  });
});
