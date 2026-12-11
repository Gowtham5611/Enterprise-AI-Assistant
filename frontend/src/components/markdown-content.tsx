"use client";

import * as React from "react";

const LazyMarkdown = React.lazy(() => import("@/components/markdown-renderer"));

export function MarkdownContent({ content }: { content: string }) {
  return (
    <div className="prose prose-sm dark:prose-invert max-w-none leading-relaxed">
      <React.Suspense
        fallback={<div className="whitespace-pre-wrap text-sm leading-relaxed">{content}</div>}
      >
        <LazyMarkdown content={content} />
      </React.Suspense>
    </div>
  );
}
