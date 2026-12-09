"use client";

import {
  Download,
  Eye,
  FileText,
  Folder,
  RefreshCw,
  Shield,
  Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export interface DocumentItem {
  id: string;
  owner_id: string;
  owner_email?: string | null;
  filename: string;
  mime: string;
  size: number;
  status: string;
  stage?: string | null;
  progress_percent?: number;
  content_hash?: string | null;
  visibility: "private" | "department" | "company" | "custom_roles";
  department: string;
  tags: string[];
  folder: string;
  page_count: number;
  coverage_report?: Record<string, number> | null;
  error?: string | null;
  created_at: string;
  updated_at: string;
}

function formatDocumentError(err?: string | null): string | null {
  if (!err) return null;
  const trimmed = err.trim();
  if (!trimmed) return null;
  const lower = trimmed.toLowerCase();
  if (
    trimmed.includes("{") ||
    lower.includes("resource_exhausted") ||
    lower.includes("traceback") ||
    lower.includes("http://") ||
    lower.includes("https://") ||
    trimmed.length > 180
  ) {
    return "Document processing encountered an upstream service error; click Retry to resume.";
  }
  return trimmed;
}

function statusVariant(status: string) {
  switch (status) {
    case "indexed":
      return "success" as const;
    case "failed":
      return "destructive" as const;
    case "queued":
      return "secondary" as const;
    default:
      return "warning" as const;
  }
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DocumentsTable({
  docs,
  isAdmin = false,
  onPreview,
  onEditPerm,
  onReprocess,
  onDelete,
  onDownload,
}: {
  docs: DocumentItem[];
  isAdmin?: boolean;
  onPreview: (doc: DocumentItem) => void;
  onEditPerm: (doc: DocumentItem) => void;
  onReprocess: (id: string) => void;
  onDelete: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
}) {
  if (docs.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
        No documents found. Drag and drop files above to get started.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full text-left text-sm">
        <thead className="border-b bg-muted/50 text-xs uppercase text-muted-foreground">
          <tr>
            <th className="px-4 py-3">File</th>
            <th className="px-4 py-3">Status</th>
            {isAdmin && <th className="px-4 py-3">Owner</th>}
            <th className="px-4 py-3">Visibility</th>
            <th className="px-4 py-3">Folder / Tags</th>
            <th className="px-4 py-3">Pages</th>
            <th className="px-4 py-3">Size</th>
            <th className="px-4 py-3 text-right">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {docs.map((doc) => (
            <tr key={doc.id} className="hover:bg-muted/30">
              <td className="px-4 py-3 font-medium">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 shrink-0 text-primary" />
                  <span className="truncate max-w-[220px]" title={doc.filename}>
                    {doc.filename}
                  </span>
                </div>
                {formatDocumentError(doc.error) && (
                  <p className="mt-1 text-xs text-destructive">
                    {formatDocumentError(doc.error)}
                  </p>
                )}
              </td>
              <td className="px-4 py-3">
                <div className="flex flex-col gap-1 min-w-[140px]">
                  <div className="flex items-center gap-2">
                    <Badge variant={statusVariant(doc.status)}>{doc.status}</Badge>
                    {doc.status === "failed" && (
                      <Button
                        variant="outline"
                        size="sm"
                        className="h-6 px-2 text-xs"
                        onClick={() => onReprocess(doc.id)}
                      >
                        Retry
                      </Button>
                    )}
                  </div>
                  {["queued", "processing", "parsing", "chunking", "embedding"].includes(doc.status) && (
                    <div className="space-y-1">
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                        <div
                          className="h-full bg-primary transition-all duration-300"
                          style={{ width: `${Math.max(5, doc.progress_percent ?? 0)}%` }}
                        />
                      </div>
                      <span className="text-[11px] text-muted-foreground">
                        {doc.stage || doc.status} ({doc.progress_percent ?? 0}%)
                      </span>
                    </div>
                  )}
                </div>
              </td>
              {isAdmin && (
                <td className="px-4 py-3 text-xs text-muted-foreground">
                  {doc.owner_email || doc.owner_id.slice(0, 8)}
                </td>
              )}
              <td className="px-4 py-3">
                <Badge variant="outline">
                  {doc.visibility} ({doc.department})
                </Badge>
              </td>
              <td className="px-4 py-3">
                <div className="flex flex-wrap items-center gap-1">
                  <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                    <Folder className="h-3 w-3" /> {doc.folder}
                  </span>
                  {doc.tags.map((t) => (
                    <Badge key={t} variant="secondary" className="text-[10px]">
                      {t}
                    </Badge>
                  ))}
                </div>
              </td>
              <td className="px-4 py-3 text-muted-foreground">{doc.page_count}</td>
              <td className="px-4 py-3 text-muted-foreground">{formatBytes(doc.size)}</td>
              <td className="px-4 py-3">
                <div className="flex items-center justify-end gap-1">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Preview ${doc.filename}`}
                    onClick={() => onPreview(doc)}
                  >
                    <Eye className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Permissions ${doc.filename}`}
                    onClick={() => onEditPerm(doc)}
                  >
                    <Shield className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Reprocess ${doc.filename}`}
                    onClick={() => onReprocess(doc.id)}
                  >
                    <RefreshCw className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Download ${doc.filename}`}
                    onClick={() => onDownload(doc)}
                  >
                    <Download className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Delete ${doc.filename}`}
                    onClick={() => onDelete(doc)}
                  >
                    <Trash2 className="h-4 w-4 text-destructive" />
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
