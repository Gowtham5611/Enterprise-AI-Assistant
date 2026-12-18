import { expect, test } from "@playwright/test";

test.describe("Mobile chat streaming scroll behavior", () => {
  test("does not snap back when user scrolls up mid-stream and jumps smoothly on pill tap", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 });

    await page.route("**/api/v1/**", async (route) => {
      const url = route.request().url();
      const method = route.request().method();
      if (url.includes("/auth/me")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: "u-scroll",
            email: "scroll-user@example.org",
            full_name: "Mobile Tester",
            role: "employee",
            department: "Engineering",
            status: "active",
          }),
        });
      }
      if (url.includes("/documents")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 20 }),
        });
      }
      if (url.includes("/chat/conversations/")) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ id: "c-scroll", title: "Verify chat scroll behavior", messages: [] }),
        });
      }
      if (url.includes("/chat/conversations")) {
        return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
      }
      if (url.includes("/chat") && method === "POST") {
        // Delay response slightly so we can scroll up mid-stream or stream 45 long paragraphs
        const parts: string[] = [
          `event: status\ndata: ${JSON.stringify({ stage: "searching documents" })}\n\n`,
        ];
        for (let i = 0; i < 80; i++) {
          parts.push(
            `event: token\ndata: ${JSON.stringify({
              token: `\n\n### Compliance Item ${i}\nDetailed enterprise policy clause covering audit logging, retention, and access isolation rules.\n`,
            })}\n\n`
          );
        }
        parts.push(`event: citations\ndata: ${JSON.stringify({ citations: [] })}\n\n`);
        parts.push(
          `event: done\ndata: ${JSON.stringify({
            message_id: "m-scroll",
            conversation_id: "c-scroll",
            verification_status: "verified",
          })}\n\n`
        );
        return route.fulfill({
          status: 200,
          headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" },
          body: parts.join(""),
        });
      }
      return route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
    });

    await page.addInitScript(() => {
      const now = Date.now();
      window.sessionStorage.setItem(
        "enterprise-ai-auth",
        JSON.stringify({
          state: {
            accessToken: "mock-token",
            refreshToken: "mock-refresh",
            sessionStartedAt: now,
            lastActivityAt: now,
            user: {
              id: "u-scroll",
              email: "scroll-user@example.org",
              name: "Mobile Tester",
              role: "employee",
              department: "Engineering",
            },
          },
          version: 0,
        })
      );
    });

    await page.goto("/chat");
    const composer = page.getByPlaceholder(/ask a question/i);
    await composer.fill("Verify chat scroll behavior");
    await page.getByRole("button", { name: /send message/i }).click();

    await page.getByText(/Compliance Item 75/i).first().waitFor({ state: "attached", timeout: 10_000 });
    const scroller = page.getByTestId("chat-message-list");
    await expect
      .poll(
        async () =>
          scroller.evaluate((el) => el.scrollHeight - el.clientHeight),
        { timeout: 5000 }
      )
      .toBeGreaterThan(200);
    const box = await scroller.boundingBox();
    expect(box).not.toBeNull();

    // User scrolls all the way up inside message container
    const posAfterUp = await scroller.evaluate((el) => {
      el.scrollTop = 20;
      el.dispatchEvent(new Event("scroll", { bubbles: true }));
      return {
        scrollTop: el.scrollTop,
        scrollHeight: el.scrollHeight,
        clientHeight: el.clientHeight,
        docOverflow: document.documentElement.scrollWidth > window.innerWidth,
      };
    });
    expect(posAfterUp.scrollHeight).toBeGreaterThan(posAfterUp.clientHeight + 80);
    expect(posAfterUp.scrollTop).toBe(20);
    expect(posAfterUp.docOverflow).toBe(false);

    // Floating "Jump to latest" pill should be visible
    const pill = page.getByTestId("jump-to-latest");
    await expect(pill).toBeVisible();

    // Tap pill -> smooth-scrolls back to bottom
    await pill.click();
    await expect
      .poll(
        async () =>
          scroller.evaluate(
            (el) => el.scrollHeight - el.scrollTop - el.clientHeight
          ),
        { timeout: 3000 }
      )
      .toBeLessThanOrEqual(80);
  });
});
