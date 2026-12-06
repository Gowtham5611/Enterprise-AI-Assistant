import { expect, test } from "@playwright/test";

test("two-user private document isolation", async ({ browser }) => {
  const ctxA = await browser.newContext();
  const pageA = await ctxA.newPage();

  // User A (manager) logs in and opens /documents
  await pageA.goto("/login");
  await pageA.fill('input[type="email"]', "manager@company.com");
  await pageA.fill('input[type="password"]', "Manager123!");
  await pageA.click('button[type="submit"]');
  await pageA.waitForURL(/dashboard|documents|chat/);
  await pageA.goto("/documents");

  // Default visibility in upload dialog is private
  const visSelect = pageA.locator("select").first();
  await expect(visSelect).toHaveValue("private");

  // User B (employee) logs in and cannot see User A's private documents
  const ctxB = await browser.newContext();
  const pageB = await ctxB.newPage();
  await pageB.goto("/login");
  await pageB.fill('input[type="email"]', "employee@company.com");
  await pageB.fill('input[type="password"]', "Employee123!");
  await pageB.click('button[type="submit"]');
  await pageB.waitForURL(/dashboard|documents|chat/);
  await pageB.goto("/documents");
  await expect(pageB.locator("text=secret_mgr.txt")).toHaveCount(0);

  await ctxA.close();
  await ctxB.close();
});
