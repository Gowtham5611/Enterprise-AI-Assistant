"use client";

import * as React from "react";
import {
  ChevronLeft,
  ChevronRight,
  FileSpreadsheet,
  QrCode,
  Search,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { API_BASE_URL, apiFetch } from "@/lib/api";
import { useAuthStore } from "@/store/auth";

export interface ViewerPage {
  page: number;
  section_title?: string | null;
  text: string;
}

const VISUAL_SOURCE_TYPES = new Set([
  "ocr",
  "figure",
  "chart",
  "table_image",
  "qr",
  "attachment",
]);

export function DocumentViewer({
  documentId,
  filename,
  mime,
  pageCount = 1,
  initialPage = 1,
  highlightText = "",
  highlightBbox = null,
  sourceType,
  extractedPages = [],
  onShareQr,
}: {
  documentId: string;
  filename: string;
  mime: string;
  pageCount?: number;
  initialPage?: number;
  highlightText?: string;
  highlightBbox?: number[] | null;
  sourceType?: string;
  extractedPages?: ViewerPage[];
  onShareQr?: () => void;
}) {
  const accessToken = useAuthStore((s) => s.accessToken);
  const preferVisual =
    Boolean(highlightBbox && highlightBbox.length === 4) ||
    Boolean(sourceType && VISUAL_SOURCE_TYPES.has(sourceType));
  const [tab, setTab] = React.useState<"visual" | "preview" | "extracted">(
    preferVisual ? "visual" : "preview"
  );
  const numPages = Math.max(1, pageCount || extractedPages.length || 1);
  const [pageNumber, setPageNumber] = React.useState<number>(initialPage);
  const [scale, setScale] = React.useState<number>(1.0);
  const [searchTerm, setSearchTerm] = React.useState<string>(highlightText.slice(0, 60));
  const [blobUrl, setBlobUrl] = React.useState<string | null>(null);
  const [fileError, setFileError] = React.useState<string | null>(null);
  const [visualUrl, setVisualUrl] = React.useState<string | null>(null);
  const [visualDims, setVisualDims] = React.useState<{ width: number; height: number } | null>(null);
  const [visualError, setVisualError] = React.useState<string | null>(null);

  const isPdf = filename.toLowerCase().endsWith(".pdf") || mime === "application/pdf";
  const isImage = /\.(png|jpe?g|gif|webp)$/i.test(filename) || mime.startsWith("image/");

  React.useEffect(() => {
    setPageNumber(initialPage || 1);
  }, [initialPage, documentId]);

  React.useEffect(() => {
    let active = true;
    let objUrl: string | null = null;
    setVisualError(null);
    setVisualUrl(null);
    if (tab !== "visual" || (!isPdf && !isImage)) return;

    apiFetch<{
      preview_url: string;
      page_width?: number | null;
      page_height?: number | null;
    }>(`/documents/${documentId}/pages/${pageNumber}/preview`)
      .then(async (meta) => {
        if (!active) return;
        if (meta.page_width && meta.page_height) {
          setVisualDims({ width: meta.page_width, height: meta.page_height });
        }
        if (meta.preview_url.startsWith("http")) {
          setVisualUrl(meta.preview_url);
          return;
        }
        const endpoint = meta.preview_url.startsWith("/api/v1")
          ? `${API_BASE_URL}${meta.preview_url.slice("/api/v1".length)}`
          : meta.preview_url;
        const imgRes = await fetch(endpoint, {
          headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
        });
        if (!imgRes.ok) throw new Error(`HTTP ${imgRes.status}`);
        const blob = await imgRes.blob();
        if (!active) return;
        objUrl = URL.createObjectURL(blob);
        setVisualUrl(objUrl);
      })
      .catch((err) => {
        if (!active) return;
        setVisualError(err instanceof Error ? err.message : "Preview unavailable");
      });

    return () => {
      active = false;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [tab, documentId, pageNumber, accessToken, isPdf, isImage]);

  React.useEffect(() => {
    let active = true;
    let objUrl: string | null = null;
    setFileError(null);
    setBlobUrl(null);

    if (tab !== "preview" || (!isPdf && !isImage)) return;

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
  }, [tab, documentId, accessToken, isPdf, isImage]);

  const downloadTablesCsv = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/documents/${documentId}/tables/export`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${filename.replace(/\.[^.]+$/, "")}-tables.csv`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Downloaded extracted tables CSV (AI-extracted, please verify)");
    } catch {
      toast.error("Failed to export extracted tables CSV");
    }
  };

  const bboxStyle = React.useMemo(() => {
    if (!highlightBbox || highlightBbox.length !== 4 || !visualDims) return null;
    const [x0, y0, x1, y1] = highlightBbox;
    const left = Math.max(0, Math.min(100, (x0 / visualDims.width) * 100));
    const top = Math.max(0, Math.min(100, (y0 / visualDims.height) * 100));
    const width = Math.max(2, Math.min(100 - left, ((x1 - x0) / visualDims.width) * 100));
    const height = Math.max(2, Math.min(100 - top, ((y1 - y0) / visualDims.height) * 100));
    return { left: `${left}%`, top: `${top}%`, width: `${width}%`, height: `${height}%` };
  }, [highlightBbox, visualDims]);

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b pb-2">
        <div className="flex flex-wrap gap-1">
          {(isPdf || isImage) && (
            <Button
              type="button"
              size="sm"
              variant={tab === "visual" ? "default" : "outline"}
              onClick={() => setTab("visual")}
              className="h-7 text-xs"
            >
              Visual Citation
            </Button>
          )}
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

        <div className="flex flex-wrap items-center gap-1">
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="h-7 gap-1 px-2 text-xs"
            onClick={downloadTablesCsv}
            title="Export extracted tables as CSV (AI-extracted, please verify)"
          >
            <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
            CSV
          </Button>
          {onShareQr && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-7 gap-1 px-2 text-xs"
              onClick={onShareQr}
              aria-label="Share document QR link"
            >
              <QrCode className="h-3.5 w-3.5" aria-hidden="true" />
              QR
            </Button>
          )}
          {(tab === "preview" || tab === "visual") && isPdf && (
            <>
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
            </>
          )}
        </div>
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

      {tab === "visual" ? (
        <div className="flex-1 overflow-auto rounded-md border bg-muted/20 p-2">
          <div className="mb-2 flex items-center justify-between text-[11px] text-muted-foreground">
            <span>
              Rendered Page {pageNumber} preview
              {sourceType ? ` (${sourceType.replace("_", " ")})` : ""}
            </span>
            {highlightBbox && highlightBbox.length === 4 && (
              <Badge variant="info" className="text-[10px]">
                Cited region highlighted
              </Badge>
            )}
          </div>
          {visualError && (
            <p className="p-4 text-xs text-destructive">
              Visual preview unavailable ({visualError}). Switch to Original File or Extracted Text.
            </p>
          )}
          {!visualUrl && !visualError && (
            <p className="p-4 text-xs text-muted-foreground">Loading page preview...</p>
          )}
          {visualUrl && (
            <div
              className="relative inline-block origin-top-left"
              style={{ transform: `scale(${scale})`, transformOrigin: "top left" }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={visualUrl}
                alt={`${filename} page ${pageNumber} preview`}
                className="max-w-full rounded border bg-white"
              />
              {bboxStyle && (
                <div
                  aria-label="Highlighted citation region"
                  style={bboxStyle}
                  className="pointer-events-none absolute rounded border-2 border-amber-500 bg-amber-400/20 shadow-sm"
                />
              )}
            </div>
          )}
        </div>
      ) : tab === "preview" ? (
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
