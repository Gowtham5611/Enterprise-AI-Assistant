import { chromium } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const BASE_URL = process.env.LIVE_URL || process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000";
const ADMIN_EMAIL = process.env.ADMIN_EMAIL || "";
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || "";

if (!ADMIN_EMAIL || !ADMIN_PASSWORD) {
  console.error("ADMIN_EMAIL and ADMIN_PASSWORD environment variables are required.");
  process.exit(1);
}

const OUT_DIR = path.resolve("..", "docs", "screenshots");
fs.mkdirSync(OUT_DIR, { recursive: true });

async function launchBrowser() {
  for (const channel of ["chrome", "msedge", undefined]) {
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
  // 1. Login -> Dashboard
  await page.goto(`${BASE_URL}/login`, { waitUntil: "networkidle" });
  await page.getByLabel(/work email/i).fill(ADMIN_EMAIL);
  await page.getByLabel(/password/i).fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: /sign in/i }).click();
  await page.waitForURL("**/dashboard", { timeout: 20000 });
  await page.waitForTimeout(1000);
  await page.screenshot({ path: path.join(OUT_DIR, "dashboard.png"), fullPage: true });

  // 2. Documents
  await page.goto(`${BASE_URL}/documents`, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT_DIR, "documents.png"), fullPage: true });

  // 3. Chat with citations
  await page.goto(`${BASE_URL}/chat`, { waitUntil: "networkidle" });
  await page
    .getByPlaceholder(/ask a question/i)
    .fill("How many paid leaves can an employee take in a year?");
  await page.getByRole("button", { name: /send message/i }).click();
  await page.waitForTimeout(10000);
  await page.screenshot({ path: path.join(OUT_DIR, "chat_citations.png"), fullPage: true });

  // 4. Research report
  await page.goto(`${BASE_URL}/research`, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT_DIR, "research_report.png"), fullPage: true });

  // 5. Agent runs
  await page.goto(`${BASE_URL}/agents`, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT_DIR, "agent_timeline.png"), fullPage: true });

  console.log("Screenshots captured successfully in", OUT_DIR);
} finally {
  await browser.close();
}
