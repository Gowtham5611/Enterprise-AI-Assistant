"use client";

import * as React from "react";
import { ChevronLeft, ChevronRight, Search, ZoomIn, ZoomOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { API_BASE_URL } from "@/lib/api";
import { useAuthStore } from "@/store/auth";

export interface ViewerPage {
  page: number;
  section_title?: string | null;
  text: string;
}

export function DocumentViewer({
  documentId,
  filename,
  mime,
  pageCount = 1,
  initialPage = 1,
  highlightText = "",
  extractedPages = [],
}: {
  documentId: string;
  filename: string;
  mime: string;
  pageCount?: number;
  initialPage?: number;
  highlightText?: string;
  extractedPages?: ViewerPage[];
}) {
  const accessToken = useAuthStore((s) => s.accessToken);
  const [tab, setTab] = React.useState<"preview" | "extracted">("preview");
  const numPages = Math.max(1, pageCount || extractedPages.length || 1);
  const [pageNumber, setPageNumber] = React.useState<number>(initialPage);
  const [scale, setScale] = React.useState<number>(1.0);
  const [searchTerm, setSearchTerm] = React.useState<string>(highlightText.slice(0, 60));
  const [blobUrl, setBlobUrl] = React.useState<string | null>(null);
  const [fileError, setFileError] = React.useState<string | null>(null);

  const isPdf = filename.toLowerCase().endsWith(".pdf") || mime === "application/pdf";
  const isImage = /\.(png|jpe?g|gif|webp)$/i.test(filename) || mime.startsWith("image/");

  React.useEffect(() => {
    setPageNumber(initialPage || 1);
  }, [initialPage, documentId]);

  React.useEffect(() => {
    let active = true;
    let objUrl: string | null = null;
    setFileError(null);
    setBlobUrl(null);

    if (!isPdf && !isImage) return;

    fetch(`${API_BASE_URL}/documents/${documentId}/file`, {
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        if (!active) return;
        objUrl = URL.createObjectURL(blob);
        setBlobUrl(objUrl);
      })
      .catch((err) => {
        if (!active) return;
        setFileError(err instanceof Error ? err.message : "Failed to load file");
      });

    return () => {
      active = false;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [documentId, accessToken, isPdf, isImage]);

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2">
        <div className="flex gap-1">
          <Button
            type="button"
            size="sm"
            variant={tab === "preview" ? "default" : "outline"}
            onClick={() => setTab("preview")}
            className="h-7 text-xs"
          >
            Original File
          </Button>
          <Button
            type="button"
            size="sm"
            variant={tab === "extracted" ? "default" : "outline"}
            onClick={() => setTab("extracted")}
            className="h-7 text-xs"
          >
            Extracted Text
          </Button>
        </div>

        {tab === "preview" && isPdf && (
          <div className="flex items-center gap-1">
            <Button
              type="button"
              size="icon"
              variant="outline"
              className="h-7 w-7"
              onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
              disabled={pageNumber <= 1}
              aria-label="Previous page"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </Button>
            <span className="px-1.5 text-xs">
              {pageNumber} / {numPages}
            </span>
            <Button
              type="button"
              size="icon"
              variant="outline"
              className="h-7 w-7"
              onClick={() => setPageNumber((p) => Math.min(numPages, p + 1))}
              disabled={pageNumber >= numPages}
              aria-label="Next page"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </Button>
            <Button
              type="button"
              size="icon"
              variant="outline"
              className="h-7 w-7"
              onClick={() => setScale((s) => Math.max(0.6, Number((s - 0.15).toFixed(2))))}
              aria-label="Zoom out"
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </Button>
            <Button
              type="button"
              size="icon"
              variant="outline"
              className="h-7 w-7"
              onClick={() => setScale((s) => Math.min(2.0, Number((s + 0.15).toFixed(2))))}
              aria-label="Zoom in"
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>

      <div className="relative">
        <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-muted-foreground" />
        <Input
          className="h-8 pl-8 text-xs"
          placeholder="Search or highlight text..."
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
        />
      </div>

      {tab === "preview" ? (
        <div className="flex-1 overflow-auto rounded-md border bg-muted/20 p-2">
          {isPdf && (
            <>
              {fileError && (
                <p className="p-4 text-xs text-destructive">
                  Failed to load PDF ({fileError}). Switch to Extracted Text tab.
                </p>
              )}
              {!blobUrl && !fileError && (
                <p className="p-4 text-xs text-muted-foreground">Loading PDF...</p>
              )}
              {blobUrl && (
                <iframe
                  key={`${blobUrl}-${pageNumber}-${scale}`}
                  src={`${blobUrl}#page=${pageNumber}&zoom=${Math.round(scale * 100)}`}
                  title={filename}
                  className="h-full min-h-[520px] w-full rounded border bg-white"
                />
              )}
            </>
          )}

          {isImage && blobUrl && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={blobUrl} alt={filename} className="max-w-full rounded border" />
          )}

          {!isPdf && !isImage && (
            <div className="space-y-3 p-2">
              {extractedPages.map((p) => (
                <div key={p.page} className="rounded border bg-background p-2.5">
                  <div className="mb-1 text-xs font-semibold text-primary">
                    {p.section_title || `Section / Sheet ${p.page}`}
                  </div>
                  <pre className="whitespace-pre-wrap font-sans text-xs text-foreground">
                    {p.text}
                  </pre>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="flex-1 space-y-3 overflow-y-auto">
          {extractedPages.map((p) => {
            const matches =
              searchTerm.trim() &&
              p.text.toLowerCase().includes(searchTerm.trim().toLowerCase());
            return (
              <div
                key={p.page}
                className={`rounded-md border p-3 ${matches ? "border-primary bg-primary/5" : ""}`}
              >
                <div className="mb-1 text-xs font-semibold text-primary">
                  Page {p.page}
                  {p.section_title ? ` — ${p.section_title}` : ""}
                </div>
                <pre className="whitespace-pre-wrap font-sans text-xs text-muted-foreground">
                  {p.text}
                </pre>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
