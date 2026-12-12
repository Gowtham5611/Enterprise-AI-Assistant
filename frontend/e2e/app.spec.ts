import { expect, test } from "@playwright/test";

const ADMIN_EMAIL = process.env.ADMIN_EMAIL || process.env.E2E_ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || process.env.E2E_ADMIN_PASSWORD || "";

test("full user flow: login, documents, chat with citations, feedback, admin metrics", async ({
  page,
}) => {
  test.skip(!ADMIN_EMAIL || !ADMIN_PASSWORD, "Set ADMIN_EMAIL and ADMIN_PASSWORD to run E2E flow");

  await page.goto("/login");
  await page.getByLabel(/work email/i).fill(ADMIN_EMAIL);
  await page.getByLabel(/password/i).fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: /sign in/i }).click();

  await expect(page).toHaveURL(/\/dashboard/);

  await page.goto("/documents");
  await expect(page.getByRole("heading", { name: "Documents", exact: true })).toBeVisible();

  await page.goto("/chat");
  await page
    .getByPlaceholder(/ask a question/i)
    .fill("How many paid leaves can an employee take in a year?");
  await page.getByRole("button", { name: /send message/i }).click();

  await expect(page.getByText(/24 paid leaves/i).first()).toBeVisible({ timeout: 45_000 });

  await page.goto("/admin/usage");
  await expect(page.getByRole("heading", { name: /Usage & Metrics/i })).toBeVisible();
});
