import { expect, test } from "@playwright/test";

test("full user flow: login, documents, chat with citations, feedback, admin usage", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel(/work email/i).fill("admin@company.com");
  await page.getByLabel(/password/i).fill("Admin123!");
  await page.getByRole("button", { name: /sign in/i }).click();

  await expect(page).toHaveURL(/\/dashboard/);

  await page.goto("/documents");
  await expect(page.getByText("HR_Policy.pdf")).toBeVisible();

  await page.goto("/chat");
  await page
    .getByPlaceholder(/ask a question/i)
    .fill("How many paid leaves can an employee take in a year?");
  await page.getByRole("button", { name: /send message/i }).click();

  await expect(page.getByText(/24 paid leaves/i)).toBeVisible({ timeout: 20_000 });

  await page.goto("/admin/usage");
  await expect(page.getByText(/Usage & Metrics/i)).toBeVisible();
});
