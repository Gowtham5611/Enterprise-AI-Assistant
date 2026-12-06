import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const OUT_DIR = path.resolve("..", "docs", "screenshots");
fs.mkdirSync(OUT_DIR, { recursive: true });

async function launchBrowser() {
  for (const channel of ["msedge", "chrome", undefined]) {
    try {
      return await chromium.launch({
        headless: true,
        ...(channel ? { channel } : {}),
      });
    } catch {
      // try next
    }
  }
  throw new Error("No Chromium/Edge/Chrome browser binary available");
}

const browser = await launchBrowser();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();

try {
  // 1. Login
  await page.goto("http://localhost:3000/login", { waitUntil: "networkidle" });
  await page.getByLabel(/work email/i).fill("admin@company.com");
  await page.getByLabel(/password/i).fill("Admin123!");
  await page.getByRole("button", { name: /sign in/i }).click();
  await page.waitForURL("**/dashboard", { timeout: 15000 });
  await page.waitForTimeout(1000);
  await page.screenshot({ path: path.join(OUT_DIR, "dashboard.png"), fullPage: true });

  // 2. Documents
  await page.goto("http://localhost:3000/documents", { waitUntil: "networkidle" });
  await page.getByText("HR_Policy.pdf").waitFor({ timeout: 10000 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, "documents.png"), fullPage: true });

  // 3. Chat with citations
  await page.goto("http://localhost:3000/chat", { waitUntil: "networkidle" });
  await page
    .getByPlaceholder(/ask a question/i)
    .fill("How many paid leaves can an employee take in a year?");
  await page.getByRole("button", { name: /send message/i }).click();
  await page.getByText(/24 paid leaves/i).waitFor({ timeout: 20000 });
  const chip = page.getByRole("button", { name: /HR_Policy\.pdf/i }).first();
  await chip.click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, "chat_citations.png"), fullPage: true });

  // 4. Research report
  await page.goto("http://localhost:3000/research", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: /run research/i }).click();
  await page.getByText(/Final Report|Research Report/i).first().waitFor({ timeout: 25000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT_DIR, "research_report.png"), fullPage: true });

  // 5. Agent timeline
  await page.goto("http://localhost:3000/agents", { waitUntil: "networkidle" });
  const firstRun = page.locator("a[href^='/agents/']").first();
  await firstRun.waitFor({ timeout: 10000 });
  await firstRun.click();
  await page.getByText(/Step Trace/i).waitFor({ timeout: 10000 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(OUT_DIR, "agent_timeline.png"), fullPage: true });

  // 6. Admin evaluation
  await page.goto("http://localhost:3000/admin/evaluation", { waitUntil: "networkidle" });
  await page.getByText(/Evaluation History/i).waitFor({ timeout: 10000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT_DIR, "admin_evaluation.png"), fullPage: true });

  console.log("All 6 screenshots captured successfully in", OUT_DIR);
} finally {
  await browser.close();
}
