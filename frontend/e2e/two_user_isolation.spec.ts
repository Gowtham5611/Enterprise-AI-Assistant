import { expect, test } from "@playwright/test";

const MANAGER_EMAIL = process.env.E2E_MANAGER_EMAIL || "";
const MANAGER_PASSWORD = process.env.E2E_MANAGER_PASSWORD || "";
const EMPLOYEE_EMAIL = process.env.E2E_EMPLOYEE_EMAIL || "";
const EMPLOYEE_PASSWORD = process.env.E2E_EMPLOYEE_PASSWORD || "";

test("two-user private document isolation", async ({ browser }) => {
  test.skip(
    !MANAGER_EMAIL || !MANAGER_PASSWORD || !EMPLOYEE_EMAIL || !EMPLOYEE_PASSWORD,
    "Set E2E_MANAGER_* and E2E_EMPLOYEE_* env vars to run two-user isolation test"
  );

  const ctxA = await browser.newContext();
  const pageA = await ctxA.newPage();

  await pageA.goto("/login");
  await pageA.fill('input[type="email"]', MANAGER_EMAIL);
  await pageA.fill('input[type="password"]', MANAGER_PASSWORD);
  await pageA.click('button[type="submit"]');
  await pageA.waitForURL(/dashboard|documents|chat/);
  await pageA.goto("/documents");

  const visSelect = pageA.locator("#upload-visibility");
  await expect(visSelect).toHaveValue("private");

  const ctxB = await browser.newContext();
  const pageB = await ctxB.newPage();
  await pageB.goto("/login");
  await pageB.fill('input[type="email"]', EMPLOYEE_EMAIL);
  await pageB.fill('input[type="password"]', EMPLOYEE_PASSWORD);
  await pageB.click('button[type="submit"]');
  await pageB.waitForURL(/dashboard|documents|chat/);
  await pageB.goto("/documents");
  await expect(pageB.locator("text=secret_mgr.txt")).toHaveCount(0);

  await ctxA.close();
  await ctxB.close();
});
