"use client";

import * as React from "react";
import {
  AlertTriangle,
  CheckSquare,
  ChevronDown,
  FileImage,
  FileSpreadsheet,
  FileText,
  Filter,
  Search,
  Square,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StatusChip } from "@/components/ui/status-chip";
import { cn } from "@/lib/utils";

export interface ScopableDocument {
  id: string;
  filename: string;
  mime?: string;
  status: string;
  progress_percent?: number;
  page_count?: number;
}

function fileTypeLabel(doc: ScopableDocument): {
  label: string;
  Icon: React.ComponentType<{ className?: string }>;
} {
  const lower = doc.filename.toLowerCase();
  const mime = (doc.mime || "").toLowerCase();
  if (mime.startsWith("image/") || /\.(png|jpe?g|webp)$/i.test(lower)) {
    return { label: "IMG", Icon: FileImage };
  }
  if (/\.(xlsx|xls|csv)$/i.test(lower)) {
    return { label: "DATA", Icon: FileSpreadsheet };
  }
  if (/\.docx?$/i.test(lower)) {
    return { label: "DOCX", Icon: FileText };
  }
  if (/\.pptx?$/i.test(lower)) {
    return { label: "PPTX", Icon: FileText };
  }
  if (/\.pdf$/i.test(lower)) {
    return { label: "PDF", Icon: FileText };
  }
  return { label: "TEXT", Icon: FileText };
}

export function DocumentScopeSelector({
  documents,
  selectedIds,
  recentIds = [],
  onChange,
  disabled = false,
}: {
  documents: ScopableDocument[];
  selectedIds: string[];
  recentIds?: string[];
  onChange: (nextIds: string[]) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = React.useState(false);
  const [query, setQuery] = React.useState("");
  const inputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    if (!open) return;
    setQuery("");
    const timer = setTimeout(() => inputRef.current?.focus(), 20);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const byId = React.useMemo(() => {
    const map = new Map<string, ScopableDocument>();
    for (const d of documents) map.set(d.id, d);
    return map;
  }, [documents]);

  const selectedSet = React.useMemo(() => new Set(selectedIds), [selectedIds]);
  const recentSet = React.useMemo(() => new Set(recentIds), [recentIds]);

  const filtered = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q
      ? documents.filter((d) => d.filename.toLowerCase().includes(q))
      : documents;
    return [...list].sort((a, b) => {
      const aSel = selectedSet.has(a.id) ? 0 : 1;
      const bSel = selectedSet.has(b.id) ? 0 : 1;
      if (aSel !== bSel) return aSel - bSel;
      const aRec = recentSet.has(a.id) ? 0 : 1;
      const bRec = recentSet.has(b.id) ? 0 : 1;
      if (aRec !== bRec) return aRec - bRec;
      return a.filename.localeCompare(b.filename);
    });
  }, [documents, query, selectedSet, recentSet]);

  const recentDocs = React.useMemo(
    () =>
      recentIds
        .map((id) => byId.get(id))
        .filter((d): d is ScopableDocument => Boolean(d))
        .slice(0, 4),
    [recentIds, byId]
  );

  const toggleDoc = (id: string) => {
    if (selectedSet.has(id)) {
      onChange(selectedIds.filter((x) => x !== id));
    } else {
      onChange([...selectedIds, id]);
    }
  };

  const triggerLabel =
    selectedIds.length === 0
      ? "Ask in: All documents"
      : selectedIds.length === 1
        ? `Ask in: ${byId.get(selectedIds[0])?.filename || "1 document"}`
        : `Ask in: ${selectedIds.length} documents`;

  return (
    <>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen(true)}
        data-testid="chat-scope-trigger"
        aria-haspopup="dialog"
        aria-expanded={open}
        title="Choose which documents this chat searches"
        className={cn(
          "inline-flex max-w-[230px] items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors min-h-[36px]",
          selectedIds.length > 0
            ? "border-primary/50 bg-primary/10 text-primary hover:bg-primary/15"
            : "border-border bg-surface-subtle text-muted-foreground hover:text-foreground hover:bg-accent",
          disabled && "opacity-60 pointer-events-none"
        )}
      >
        <Filter className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span className="truncate">{triggerLabel}</span>
        <ChevronDown className="h-3.5 w-3.5 shrink-0 opacity-70" aria-hidden="true" />
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Select documents for chat scope"
        >
          <div
            className="fixed inset-0 bg-slate-950/55 backdrop-blur-sm"
            onClick={() => setOpen(false)}
            aria-hidden="true"
          />
          <div className="relative z-10 flex max-h-[82dvh] w-full flex-col overflow-hidden rounded-t-2xl border border-border bg-card shadow-2xl sm:max-w-lg sm:rounded-2xl">
            <div className="flex items-center justify-between border-b border-border px-4 py-3">
              <div>
                <h2 className="text-sm font-semibold text-foreground">
                  Search Scope ({selectedIds.length === 0 ? "All documents" : `${selectedIds.length} selected`})
                </h2>
                <p className="text-[11px] text-muted-foreground">
                  Restrict answers and citations to specific files, or leave clear to search all permitted files.
                </p>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label="Close document selector"
                onClick={() => setOpen(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>

            <div className="border-b border-border px-4 py-2.5 space-y-2">
              <div className="relative">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <input
                  ref={inputRef}
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filter by filename..."
                  aria-label="Filter selectable documents"
                  className="h-9 w-full rounded-lg border border-border bg-background pl-9 pr-3 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                <div className="flex items-center gap-1.5">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="h-7 px-2 text-[11px]"
                    onClick={() => onChange(documents.map((d) => d.id))}
                    disabled={documents.length === 0}
                  >
                    Select all ({documents.length})
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="h-7 px-2 text-[11px]"
                    onClick={() => onChange([])}
                    disabled={selectedIds.length === 0}
                  >
                    All documents (clear)
                  </Button>
                </div>
                <span className="text-muted-foreground">
                  {filtered.length} file{filtered.length === 1 ? "" : "s"}
                </span>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-3 space-y-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
              {recentDocs.length > 0 && !query.trim() && (
                <div className="space-y-1.5">
                  <p className="px-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                    Recently Used
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {recentDocs.map((doc) => {
                      const active = selectedSet.has(doc.id);
                      return (
                        <button
                          key={`recent-${doc.id}`}
                          type="button"
                          onClick={() => toggleDoc(doc.id)}
                          className={cn(
                            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] transition-colors",
                            active
                              ? "border-primary bg-primary/10 text-primary font-medium"
                              : "border-border bg-surface-subtle text-foreground hover:bg-accent"
                          )}
                        >
                          <span className="max-w-[160px] truncate">{doc.filename}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {filtered.length === 0 ? (
                <p className="py-8 text-center text-xs text-muted-foreground">
                  No accessible documents match your search.
                </p>
              ) : (
                <div className="space-y-1">
                  {filtered.map((doc) => {
                    const checked = selectedSet.has(doc.id);
                    const { label, Icon } = fileTypeLabel(doc);
                    const isBusy = ["queued", "parsing", "chunking", "embedding"].includes(
                      doc.status
                    );
                    const isFailed = doc.status === "failed";
                    return (
                      <button
                        key={doc.id}
                        type="button"
                        role="checkbox"
                        aria-checked={checked}
                        onClick={() => toggleDoc(doc.id)}
                        className={cn(
                          "flex w-full items-center justify-between gap-2.5 rounded-lg border px-3 py-2 text-left text-xs transition-colors min-h-[44px]",
                          checked
                            ? "border-primary/50 bg-primary/10"
                            : "border-border/70 bg-card hover:bg-accent"
                        )}
                      >
                        <div className="flex min-w-0 items-center gap-2.5">
                          {checked ? (
                            <CheckSquare className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                          ) : (
                            <Square className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                          )}
                          <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                          <div className="min-w-0">
                            <p className="truncate font-medium text-foreground">{doc.filename}</p>
                            <div className="flex items-center gap-1.5 text-[10px] text-muted-foreground">
                              <Badge variant="outline" className="px-1 py-0 text-[9px]">
                                {label}
                              </Badge>
                              {typeof doc.page_count === "number" && doc.page_count > 0 && (
                                <span>{doc.page_count}p</span>
                              )}
                              {isBusy && (
                                <span className="text-amber-600 dark:text-amber-400">
                                  Indexing {doc.progress_percent ?? 0}%
                                </span>
                              )}
                              {isFailed && (
                                <span className="inline-flex items-center gap-0.5 text-destructive">
                                  <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                                  Failed
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                        <StatusChip status={doc.status} />
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-2.5 bg-surface-subtle/50">
              <Button type="button" size="sm" onClick={() => setOpen(false)}>
                Done
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

export function DocumentScopeChips({
  documents,
  selectedIds,
  onRemove,
  onClearAll,
}: {
  documents: ScopableDocument[];
  selectedIds: string[];
  onRemove: (id: string) => void;
  onClearAll: () => void;
}) {
  if (selectedIds.length === 0) return null;

  const byId = new Map(documents.map((d) => [d.id, d]));
  const selectedDocs = selectedIds.map(
    (id) => byId.get(id) ?? { id, filename: `${id.slice(0, 8)}...`, status: "indexed" }
  );
  const warnings = selectedDocs.filter(
    (d) =>
      d.status === "failed" ||
      ["queued", "parsing", "chunking", "embedding"].includes(d.status)
  );

  return (
    <div
      data-testid="chat-scope-chips"
      className="space-y-1.5 border-t border-border/60 bg-surface-subtle/50 px-3 py-2 text-xs"
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] font-medium text-muted-foreground">Scope:</span>
        {selectedDocs.map((doc) => (
          <span
            key={doc.id}
            className="inline-flex items-center gap-1 rounded-full border border-primary/40 bg-primary/10 px-2.5 py-0.5 text-[11px] font-medium text-primary"
          >
            <span className="max-w-[160px] truncate">{doc.filename}</span>
            <button
              type="button"
              onClick={() => onRemove(doc.id)}
              aria-label={`Remove ${doc.filename} from scope`}
              className="rounded-full p-0.5 hover:bg-primary/20"
            >
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
        <button
          type="button"
          onClick={onClearAll}
          className="text-[11px] font-medium text-muted-foreground hover:text-foreground underline"
        >
          All documents
        </button>
      </div>
      {warnings.length > 0 && (
        <div
          role="status"
          className="flex items-center gap-1.5 text-[11px] text-amber-700 dark:text-amber-300"
        >
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>
            {warnings
              .map((w) =>
                w.status === "failed"
                  ? `${w.filename} failed indexing`
                  : `${w.filename} is still indexing (${w.progress_percent ?? 0}%)`
              )
              .join("; ")}
          </span>
        </div>
      )}
    </div>
  );
}
