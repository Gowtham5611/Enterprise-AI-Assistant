"use client";

import * as React from "react";

const BOTTOM_THRESHOLD_PX = 80;

export interface UseStickToBottomReturn {
  scrollRef: React.RefObject<HTMLDivElement>;
  contentRef: React.RefObject<HTMLDivElement>;
  isAtBottom: boolean;
  hasNewContent: boolean;
  onScroll: () => void;
  scrollToBottom: (behavior?: ScrollBehavior) => void;
  resetFollowing: () => void;
  notifyContentUpdated: () => void;
  captureScrollHeightBeforePrepend: () => void;
}

export function useStickToBottom(): UseStickToBottomReturn {
  const scrollRef = React.useRef<HTMLDivElement | null>(null);
  const contentRef = React.useRef<HTMLDivElement | null>(null);
  const followingRef = React.useRef(true);
  const programmaticScrollRef = React.useRef(false);
  const prevScrollTopRef = React.useRef(0);
  const prependHeightRef = React.useRef<number | null>(null);

  const [isAtBottom, setIsAtBottom] = React.useState(true);
  const [hasNewContent, setHasNewContent] = React.useState(false);

  const scrollToBottom = React.useCallback((behavior: ScrollBehavior = "smooth") => {
    const el = scrollRef.current;
    followingRef.current = true;
    setIsAtBottom(true);
    setHasNewContent(false);
    if (!el) return;
    programmaticScrollRef.current = true;
    if (typeof el.scrollTo === "function") {
      el.scrollTo({ top: el.scrollHeight, behavior });
    } else {
      el.scrollTop = el.scrollHeight;
    }
    prevScrollTopRef.current = el.scrollHeight;
    window.setTimeout(() => {
      programmaticScrollRef.current = false;
    }, 120);
  }, []);

  const resetFollowing = React.useCallback(() => {
    followingRef.current = true;
    setIsAtBottom(true);
    setHasNewContent(false);
  }, []);

  const captureScrollHeightBeforePrepend = React.useCallback(() => {
    if (scrollRef.current) {
      prependHeightRef.current = scrollRef.current.scrollHeight;
    }
  }, []);

  const onScroll = React.useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const scrolledUpManually =
      !programmaticScrollRef.current && el.scrollTop < prevScrollTopRef.current - 4;
    prevScrollTopRef.current = el.scrollTop;

    const withinThreshold = distance <= BOTTOM_THRESHOLD_PX;
    if (scrolledUpManually && !withinThreshold) {
      followingRef.current = false;
      setIsAtBottom(false);
      return;
    }
    if (withinThreshold) {
      followingRef.current = true;
      setIsAtBottom(true);
      setHasNewContent(false);
    } else if (!programmaticScrollRef.current) {
      followingRef.current = false;
      setIsAtBottom(false);
    }
  }, []);

  const notifyContentUpdated = React.useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;

    if (prependHeightRef.current !== null) {
      const delta = el.scrollHeight - prependHeightRef.current;
      prependHeightRef.current = null;
      if (delta > 0) {
        programmaticScrollRef.current = true;
        el.scrollTop += delta;
        prevScrollTopRef.current = el.scrollTop;
        programmaticScrollRef.current = false;
      }
      return;
    }

    if (followingRef.current) {
      programmaticScrollRef.current = true;
      el.scrollTop = el.scrollHeight;
      prevScrollTopRef.current = el.scrollTop;
      programmaticScrollRef.current = false;
      setIsAtBottom(true);
      setHasNewContent(false);
    } else {
      setIsAtBottom(false);
      setHasNewContent(true);
    }
  }, []);

  React.useEffect(() => {
    const contentEl = contentRef.current;
    if (!contentEl || typeof ResizeObserver === "undefined") return;
    let lastHeight = contentEl.getBoundingClientRect().height;
    const ro = new ResizeObserver((entries) => {
      const entry = entries[0];
      const nextHeight = entry ? entry.contentRect.height : contentEl.getBoundingClientRect().height;
      if (Math.abs(nextHeight - lastHeight) > 1) {
        lastHeight = nextHeight;
        notifyContentUpdated();
      }
    });
    ro.observe(contentEl);
    return () => ro.disconnect();
  }, [notifyContentUpdated]);

  return {
    scrollRef,
    contentRef,
    isAtBottom,
    hasNewContent,
    onScroll,
    scrollToBottom,
    resetFollowing,
    notifyContentUpdated,
    captureScrollHeightBeforePrepend,
  };
}
