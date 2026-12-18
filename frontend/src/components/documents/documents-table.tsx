"use client";

import {
  Download,
  Eye,
  FileSpreadsheet,
  FileText,
  Folder,
  MessageSquare,
  MoreHorizontal,
  QrCode,
  RefreshCw,
  Shield,
  Trash2,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuItem, DropdownMenuSeparator } from "@/components/ui/dropdown-menu";
import { EmptyState } from "@/components/ui/empty-state";
import { Progress } from "@/components/ui/progress";
import { StatusChip } from "@/components/ui/status-chip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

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
  coverage_report?: Record<string, unknown> | null;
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

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DocumentsTable({
  docs,
  isAdmin = false,
  selectedIds = [],
  onToggleSelect,
  onToggleSelectAll,
  onPreview,
  onEditPerm,
  onReprocess,
  onDelete,
  onDownload,
  onChatWithDocument,
  onShareQr,
  onExportCsv,
}: {
  docs: DocumentItem[];
  isAdmin?: boolean;
  selectedIds?: string[];
  onToggleSelect?: (id: string) => void;
  onToggleSelectAll?: (checked: boolean) => void;
  onPreview: (doc: DocumentItem) => void;
  onEditPerm: (doc: DocumentItem) => void;
  onReprocess: (id: string) => void;
  onDelete: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onChatWithDocument?: (doc: DocumentItem) => void;
  onShareQr?: (doc: DocumentItem) => void;
  onExportCsv?: (doc: DocumentItem) => void;
}) {
  if (docs.length === 0) {
    return (
      <EmptyState
        icon={FileText}
        title="No documents match your current filters"
        description="Upload a new file above or adjust your search, folder, or status filter."
      />
    );
  }

  const selectable = Boolean(onToggleSelect && onToggleSelectAll);
  const allSelected = selectable && docs.length > 0 && docs.every((d) => selectedIds.includes(d.id));

  return (
    <Table>
      <TableHeader>
        <TableRow>
          {selectable && (
            <TableHead className="w-10">
              <input
                type="checkbox"
                aria-label="Select all documents"
                checked={allSelected}
                onChange={(e) => onToggleSelectAll?.(e.target.checked)}
                className="h-4 w-4 rounded border-input accent-primary"
              />
            </TableHead>
          )}
          <TableHead>File</TableHead>
          <TableHead>Status</TableHead>
          {isAdmin && <TableHead>Owner</TableHead>}
          <TableHead>Visibility</TableHead>
          <TableHead>Folder / Tags</TableHead>
          <TableHead>Pages</TableHead>
          <TableHead>Size</TableHead>
          <TableHead className="text-right">Actions</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {docs.map((doc) => {
          const isBusy = [
            "queued",
            "pending_upload",
            "processing",
            "parsing",
            "chunking",
            "embedding",
          ].includes(doc.status);
          const isChecked = selectedIds.includes(doc.id);

          return (
            <TableRow key={doc.id} data-state={isChecked ? "selected" : undefined}>
              {selectable && (
                <TableCell className="w-10">
                  <input
                    type="checkbox"
                    aria-label={`Select ${doc.filename}`}
                    checked={isChecked}
                    onChange={() => onToggleSelect?.(doc.id)}
                    className="h-4 w-4 rounded border-input accent-primary"
                  />
                </TableCell>
              )}
              <TableCell className="font-medium">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                    <FileText className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <div className="min-w-0">
                    <p className="truncate max-w-[165px] sm:max-w-[195px]" title={doc.filename}>
                      {doc.filename}
                    </p>
                    {formatDocumentError(doc.error) && (
                      <p className="mt-0.5 max-w-[195px] text-xs text-destructive">
                        {formatDocumentError(doc.error)}
                      </p>
                    )}
                  </div>
                </div>
              </TableCell>

              <TableCell>
                <div className="flex flex-col gap-1.5 min-w-[140px]">
                  <div className="flex items-center gap-2">
                    <StatusChip status={doc.status} />
                    {doc.status === "failed" && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-6 px-2 text-xs"
                        onClick={() => onReprocess(doc.id)}
                      >
                        Retry
                      </Button>
                    )}
                  </div>
                  {isBusy && (
                    <div className="space-y-1">
                      <Progress
                        value={Math.max(6, doc.progress_percent ?? 0)}
                        label={`Indexing progress for ${doc.filename}`}
                      />
                      <span className="text-[11px] text-muted-foreground">
                        {doc.stage || doc.status} ({doc.progress_percent ?? 0}%)
                      </span>
                    </div>
                  )}
                </div>
              </TableCell>

              {isAdmin && (
                <TableCell className="text-xs text-muted-foreground">
                  <span className="block max-w-[130px] truncate" title={doc.owner_email || doc.owner_id}>
                    {doc.owner_email || doc.owner_id.slice(0, 8)}
                  </span>
                </TableCell>
              )}

              <TableCell>
                <Badge variant="outline" className="whitespace-nowrap">
                  {doc.visibility} ({doc.department})
                </Badge>
              </TableCell>

              <TableCell>
                <div className="flex flex-wrap items-center gap-1">
                  <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
                    <Folder className="h-3 w-3" aria-hidden="true" />
                    {doc.folder}
                  </span>
                  {doc.tags.map((t) => (
                    <Badge key={t} variant="secondary" className="text-[10px]">
                      {t}
                    </Badge>
                  ))}
                </div>
              </TableCell>

              <TableCell className="font-mono text-xs text-muted-foreground">
                {doc.page_count}
              </TableCell>

              <TableCell className="font-mono text-xs text-muted-foreground whitespace-nowrap">
                {formatBytes(doc.size)}
              </TableCell>

              <TableCell className="text-right">
                <div className="inline-flex items-center justify-end gap-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    onClick={() => onPreview(doc)}
                    aria-label={`Preview ${doc.filename}`}
                    title="Preview document"
                  >
                    <Eye className="h-4 w-4" />
                  </Button>

                  <DropdownMenu
                    trigger={
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-sm"
                        aria-label={`Actions for ${doc.filename}`}
                        title="More actions"
                      >
                        <MoreHorizontal className="h-4 w-4" />
                      </Button>
                    }
                  >
                    <DropdownMenuItem onClick={() => onEditPerm(doc)}>
                      <Shield className="h-3.5 w-3.5" aria-hidden="true" />
                      Permissions
                    </DropdownMenuItem>
                    {onChatWithDocument && (
                      <DropdownMenuItem onClick={() => onChatWithDocument(doc)}>
                        <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
                        Chat with this document
                      </DropdownMenuItem>
                    )}
                    <DropdownMenuItem onClick={() => onReprocess(doc.id)}>
                      <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                      Reprocess
                    </DropdownMenuItem>
                    <DropdownMenuItem onClick={() => onDownload(doc)}>
                      <Download className="h-3.5 w-3.5" aria-hidden="true" />
                      Download
                    </DropdownMenuItem>
                    {onExportCsv && (
                      <DropdownMenuItem onClick={() => onExportCsv(doc)}>
                        <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
                        Export Tables CSV
                      </DropdownMenuItem>
                    )}
                    {onShareQr && (
                      <DropdownMenuItem onClick={() => onShareQr(doc)}>
                        <QrCode className="h-3.5 w-3.5" aria-hidden="true" />
                        Share QR Link
                      </DropdownMenuItem>
                    )}
                    <DropdownMenuSeparator />
                    <DropdownMenuItem destructive onClick={() => onDelete(doc)}>
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      Delete permanently
                    </DropdownMenuItem>
                  </DropdownMenu>
                </div>
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
