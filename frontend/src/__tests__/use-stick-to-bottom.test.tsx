import * as React from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useStickToBottom } from "@/hooks/use-stick-to-bottom";

function ScrollHarness() {
  const { scrollRef, contentRef, isAtBottom, hasNewContent, onScroll, scrollToBottom, notifyContentUpdated } =
    useStickToBottom();

  return (
    <div>
      <div
        data-testid="scroller"
        ref={scrollRef}
        onScroll={onScroll}
        style={{ height: 300, overflowY: "auto" }}
      >
        <div ref={contentRef}>content</div>
      </div>
      <span data-testid="state">
        {isAtBottom ? "bottom" : "away"}:{hasNewContent ? "new" : "clean"}
      </span>
      <button type="button" onClick={() => scrollToBottom("auto")}>
        Jump to latest
      </button>
      <button type="button" onClick={notifyContentUpdated}>
        Add token
      </button>
    </div>
  );
}

describe("useStickToBottom", () => {
  it("pauses auto-follow when user scrolls up beyond 80px and resumes only on jump-to-latest", () => {
    render(<ScrollHarness />);
    const scroller = screen.getByTestId("scroller");

    let scrollHeight = 1000;
    let clientHeight = 300;
    let scrollTop = 700;

    Object.defineProperty(scroller, "scrollHeight", {
      configurable: true,
      get: () => scrollHeight,
    });
    Object.defineProperty(scroller, "clientHeight", {
      configurable: true,
      get: () => clientHeight,
    });
    Object.defineProperty(scroller, "scrollTop", {
      configurable: true,
      get: () => scrollTop,
      set: (v: number) => {
        scrollTop = v;
      },
    });
    scroller.scrollTo = ((opts?: ScrollToOptions) => {
      if (opts && typeof opts.top === "number") scrollTop = opts.top;
    }) as typeof scroller.scrollTo;

    // Initial at bottom: content grows -> auto-follows
    scrollHeight = 1200;
    act(() => {
      fireEvent.click(screen.getByText("Add token"));
    });
    expect(scrollTop).toBe(1200);
    expect(screen.getByTestId("state")).toHaveTextContent("bottom:clean");

    // User scrolls up to 200 (distance 1000 - 300 = 700 > 80px)
    scrollTop = 200;
    act(() => {
      fireEvent.scroll(scroller);
    });
    expect(screen.getByTestId("state")).toHaveTextContent("away:clean");

    // Stream emits more tokens -> must NOT jump scrollTop back down!
    scrollHeight = 1400;
    act(() => {
      fireEvent.click(screen.getByText("Add token"));
    });
    expect(scrollTop).toBe(200);
    expect(screen.getByTestId("state")).toHaveTextContent("away:new");

    // User taps Jump to latest -> jumps to bottom & resumes following
    act(() => {
      fireEvent.click(screen.getByText("Jump to latest"));
    });
    expect(scrollTop).toBe(1400);
    expect(screen.getByTestId("state")).toHaveTextContent("bottom:clean");

    scrollHeight = 1600;
    act(() => {
      fireEvent.click(screen.getByText("Add token"));
    });
    expect(scrollTop).toBe(1600);
  });
});
