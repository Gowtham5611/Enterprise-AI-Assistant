"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { QrCode, RefreshCw, Search, Trash2, UploadCloud } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import {
  DocumentsTable,
  type DocumentItem,
} from "@/components/documents/documents-table";
import { DocumentViewer } from "@/components/documents/document-viewer";
import { Button } from "@/components/ui/button";

const QrScannerDialog = dynamic(
  () => import("@/components/qr/qr-scanner-dialog").then((m) => m.QrScannerDialog),
  { ssr: false }
);
const QrShareDialog = dynamic(
  () => import("@/components/qr/qr-share-dialog").then((m) => m.QrShareDialog),
  { ssr: false }
);
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, Drawer } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Progress } from "@/components/ui/progress";
import { Select } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import {
  API_BASE_URL,
  ApiClientError,
  apiFetch,
  uploadDocumentWithPresignedFallback,
} from "@/lib/api";
import { useAuthStore } from "@/store/auth";

interface PaginatedDocs {
  items: DocumentItem[];
  total: number;
  page: number;
  page_size: number;
}

interface PagePreview {
  page: number;
  section_title?: string | null;
  text: string;
}

interface UploadQueueItem {
  id: string;
  name: string;
  status: "uploading" | "queued" | "failed";
  progress: number;
  error?: string;
}

export default function DocumentsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);
  const [search, setSearch] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("");
  const [folderFilter, setFolderFilter] = React.useState("");
  const [tagFilter, setTagFilter] = React.useState("");
  const [visibility, setVisibility] = React.useState<DocumentItem["visibility"]>("private");
  const [uploadFolder, setUploadFolder] = React.useState("/");
  const [uploadTags, setUploadTags] = React.useState("");
  const [showUploadOptions, setShowUploadOptions] = React.useState(false);
  const [uploading, setUploading] = React.useState(false);
  const [dragOver, setDragOver] = React.useState(false);
  const [uploadQueue, setUploadQueue] = React.useState<UploadQueueItem[]>([]);
  const [selectedIds, setSelectedIds] = React.useState<string[]>([]);

  const [previewDoc, setPreviewDoc] = React.useState<DocumentItem | null>(null);
  const [previewInitialPage, setPreviewInitialPage] = React.useState<number>(1);
  const [qrScannerOpen, setQrScannerOpen] = React.useState(false);
  const [shareQrDoc, setShareQrDoc] = React.useState<DocumentItem | null>(null);
  const [permDoc, setPermDoc] = React.useState<DocumentItem | null>(null);
  const [deleteTarget, setDeleteTarget] = React.useState<DocumentItem | null>(null);
  const [permVisibility, setPermVisibility] = React.useState<DocumentItem["visibility"]>("private");
  const [permDept, setPermDept] = React.useState("HR");
  const [permRoles, setPermRoles] = React.useState("");

  const docsQuery = useQuery({
    queryKey: ["documents", search, statusFilter, folderFilter, tagFilter],
    queryFn: () => {
      const params = new URLSearchParams();
      if (search) params.set("search", search);
      if (statusFilter) params.set("status", statusFilter);
      if (folderFilter) params.set("folder", folderFilter);
      if (tagFilter) params.set("tag", tagFilter);
      return apiFetch<PaginatedDocs>(`/documents?${params.toString()}`);
    },
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      const hasPending = items.some((d) =>
        ["queued", "pending_upload", "processing", "parsing", "chunking", "embedding"].includes(
          d.status.toLowerCase()
        )
      );
      return hasPending ? 2500 : false;
    },
  });

  const pagesQuery = useQuery({
    queryKey: ["document-pages", previewDoc?.id],
    enabled: Boolean(previewDoc),
    queryFn: () => apiFetch<PagePreview[]>(`/documents/${previewDoc!.id}/pages`),
  });

  const handleUploadFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);
    setUploading(true);
    const initialQueue: UploadQueueItem[] = files.map((f, idx) => ({
      id: `${Date.now()}-${idx}`,
      name: f.name,
      status: "uploading",
      progress: 15,
    }));
    setUploadQueue(initialQueue);

    let successCount = 0;
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      const qid = initialQueue[i].id;
      try {
        setUploadQueue((prev) =>
          prev.map((q) => (q.id === qid ? { ...q, progress: 50 } : q))
        );
        await uploadDocumentWithPresignedFallback(file, {
          visibility,
          folder: uploadFolder || "/",
          tags: uploadTags,
        });
        successCount++;
        setUploadQueue((prev) =>
          prev.map((q) => (q.id === qid ? { ...q, status: "queued", progress: 100 } : q))
        );
      } catch (err) {
        const msg = err instanceof ApiClientError ? err.message : "Upload failed";
        setUploadQueue((prev) =>
          prev.map((q) => (q.id === qid ? { ...q, status: "failed", error: msg } : q))
        );
        toast.error(`${file.name}: ${msg}`);
      }
    }

    if (successCount > 0) {
      toast.success(`Uploaded ${successCount} file(s) to indexing pipeline`);
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    }
    setUploading(false);
  };

  const reprocessMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<DocumentItem>(`/documents/${id}/reprocess`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Reprocessing queued");
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Failed to reprocess");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch<{ message: string }>(`/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Document deleted");
      setDeleteTarget(null);
      setSelectedIds([]);
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Delete failed");
    },
  });

  const bulkDelete = async () => {
    for (const id of selectedIds) {
      await apiFetch(`/documents/${id}`, { method: "DELETE" }).catch(() => null);
    }
    toast.success(`Deleted ${selectedIds.length} document(s)`);
    setSelectedIds([]);
    queryClient.invalidateQueries({ queryKey: ["documents"] });
  };

  const bulkReprocess = async () => {
    for (const id of selectedIds) {
      await apiFetch(`/documents/${id}/reprocess`, { method: "POST" }).catch(() => null);
    }
    toast.success(`Queued ${selectedIds.length} document(s) for reprocessing`);
    setSelectedIds([]);
    queryClient.invalidateQueries({ queryKey: ["documents"] });
  };

  const permMutation = useMutation({
    mutationFn: (doc: DocumentItem) =>
      apiFetch<DocumentItem>(`/documents/${doc.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          visibility: permVisibility,
          department: permDept,
          allowed_roles: permRoles
            .split(",")
            .map((r) => r.trim())
            .filter(Boolean),
        }),
      }),
    onSuccess: () => {
      toast.success("Permissions updated");
      setPermDoc(null);
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Update failed");
    },
  });

  const handleDownload = async (doc: DocumentItem) => {
    try {
      const res = await fetch(`${API_BASE_URL}/documents/${doc.id}/download`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error("Download failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = doc.filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      toast.error("Failed to download file");
    }
  };

  const handleExportCsv = async (doc: DocumentItem) => {
    try {
      const res = await fetch(`${API_BASE_URL}/documents/${doc.id}/tables/export`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      });
      if (!res.ok) throw new Error("Export failed");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${doc.filename.replace(/\.[^.]+$/, "")}-tables.csv`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Downloaded extracted tables CSV (AI-extracted, please verify)");
    } catch {
      toast.error("Failed to export extracted tables CSV");
    }
  };

  const docs = React.useMemo(() => docsQuery.data?.items ?? [], [docsQuery.data?.items]);

  React.useEffect(() => {
    const onOpenQr = () => setQrScannerOpen(true);
    window.addEventListener("open-qr-scanner", onOpenQr);
    return () => window.removeEventListener("open-qr-scanner", onOpenQr);
  }, []);

  React.useEffect(() => {
    if (typeof window === "undefined" || docs.length === 0) return;
    const params = new URLSearchParams(window.location.search);
    const targetId = params.get("doc");
    if (!targetId) return;
    const found = docs.find((d) => d.id === targetId);
    if (found) {
      const p = Number(params.get("page") || "1");
      setPreviewInitialPage(Number.isFinite(p) && p >= 1 ? p : 1);
      setPreviewDoc(found);
    }
  }, [docs]);

  return (
    <AuthGuard>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Workspace", href: "/dashboard" }, { label: "Documents" }]}
            title="Documents"
            description="Upload PDF, DOCX, PPTX, XLSX, CSV, TXT, MD, or images (PNG, JPG, WEBP) with role-based visibility."
          />

          {/* Upload Dropzone Card */}
          <Card>
            <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
              <div>
                <CardTitle>Upload Documents</CardTitle>
                <CardDescription>
                  Default visibility is private unless shared with a department or organization.
                </CardDescription>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setQrScannerOpen(true)}
                data-testid="documents-scan-qr"
              >
                <QrCode className="h-4 w-4" aria-hidden="true" />
                Scan QR
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              <label
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  handleUploadFiles(e.dataTransfer.files);
                }}
                className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed p-5 sm:p-6 text-center transition-colors duration-150 ${
                  dragOver
                    ? "border-primary bg-primary/5"
                    : "border-border bg-surface-subtle/40 hover:border-primary/50"
                }`}
              >
                <div className="mb-2.5 flex h-10 w-10 items-center justify-center rounded-full bg-primary/10 text-primary">
                  <UploadCloud className="h-5 w-5" aria-hidden="true" />
                </div>
                <span className="text-sm font-medium text-foreground">
                  {uploading
                    ? "Uploading files to queue..."
                    : "Drop files here or choose files"}
                </span>
                <span className="mt-1 text-xs text-muted-foreground">
                  PDF, DOCX, PPTX, XLSX, CSV, TXT, MD, PNG, JPG, WEBP
                </span>
                <span className="mt-3 inline-flex min-h-[44px] items-center rounded-lg border border-border bg-card px-4 py-2 text-xs font-semibold text-foreground shadow-sm">
                  {uploading ? "Uploading..." : "Choose files"}
                </span>
                <input
                  type="file"
                  multiple
                  aria-label="Upload document files"
                  className="sr-only"
                  accept=".pdf,.docx,.pptx,.xlsx,.xls,.csv,.txt,.md,.png,.jpg,.jpeg,.webp"
                  onChange={(e) => handleUploadFiles(e.target.files)}
                  disabled={uploading}
                />
              </label>

              <div className="rounded-lg border border-border/70 bg-surface-subtle/40">
                <button
                  type="button"
                  onClick={() => setShowUploadOptions((prev) => !prev)}
                  aria-expanded={showUploadOptions}
                  data-testid="upload-options-toggle"
                  className="flex min-h-[44px] w-full items-center justify-between px-3 py-2 text-left text-xs font-medium text-foreground hover:bg-accent/50 rounded-lg"
                >
                  <span>
                    Upload options:{" "}
                    <span className="text-muted-foreground font-normal">
                      {visibility} · {uploadFolder || "/"}
                      {uploadTags.trim() ? ` · ${uploadTags.trim()}` : ""}
                    </span>
                  </span>
                  <span className="text-primary">{showUploadOptions ? "Hide" : "Customize"}</span>
                </button>
                {showUploadOptions && (
                  <div className="grid gap-3 border-t border-border/70 p-3 sm:grid-cols-3">
                    <Select
                      id="upload-visibility"
                      label="Visibility"
                      value={visibility}
                      onChange={(e) =>
                        setVisibility(e.target.value as DocumentItem["visibility"])
                      }
                    >
                      <option value="private">Private</option>
                      <option value="department">Department only</option>
                      <option value="company">Company-wide</option>
                      <option value="custom_roles">Custom roles</option>
                    </Select>
                    <Input
                      id="upload-folder"
                      label="Folder"
                      value={uploadFolder}
                      onChange={(e) => setUploadFolder(e.target.value)}
                      placeholder="/policies"
                    />
                    <Input
                      id="upload-tags"
                      label="Tags (comma-separated)"
                      value={uploadTags}
                      onChange={(e) => setUploadTags(e.target.value)}
                      placeholder="hr, 2026"
                    />
                  </div>
                )}
              </div>

              {uploadQueue.length > 0 && (
                <div className="space-y-2 rounded-xl border border-border bg-surface-subtle/50 p-3">
                  <div className="flex items-center justify-between text-xs font-semibold">
                    <span>Upload Queue ({uploadQueue.length})</span>
                    {!uploading && (
                      <button
                        type="button"
                        onClick={() => setUploadQueue([])}
                        className="text-muted-foreground hover:text-foreground"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                  {uploadQueue.map((q) => (
                    <div key={q.id} className="space-y-1 text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-medium">{q.name}</span>
                        <StatusChip status={q.status} />
                      </div>
                      <Progress value={q.progress} label={`Upload ${q.name}`} />
                      {q.error && <p className="text-destructive">{q.error}</p>}
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Search & Filters */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                aria-label="Search documents by filename"
                className="pl-9"
                placeholder="Search filename..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <Select
              aria-label="Filter by indexing status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="queued">Queued</option>
              <option value="parsing">Parsing</option>
              <option value="chunking">Chunking</option>
              <option value="embedding">Embedding</option>
              <option value="indexed">Indexed</option>
              <option value="failed">Failed</option>
            </Select>
            <Input
              aria-label="Filter by folder"
              placeholder="Filter folder..."
              value={folderFilter}
              onChange={(e) => setFolderFilter(e.target.value)}
            />
            <Input
              aria-label="Filter by tag"
              placeholder="Filter tag..."
              value={tagFilter}
              onChange={(e) => setTagFilter(e.target.value)}
            />
          </div>

          {/* Bulk Action Bar */}
          {selectedIds.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/30 bg-primary/5 px-4 py-2.5 text-xs">
              <span className="font-medium text-foreground">
                {selectedIds.length} document(s) selected
              </span>
              <div className="flex items-center gap-2">
                <Button type="button" variant="outline" size="sm" onClick={bulkReprocess}>
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  Reprocess selected
                </Button>
                <Button type="button" variant="destructive" size="sm" onClick={bulkDelete}>
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Delete selected
                </Button>
              </div>
            </div>
          )}

          {/* Table */}
          {docsQuery.isLoading ? (
            <TableSkeleton rows={6} cols={6} />
          ) : (
            <DocumentsTable
              docs={docs}
              isAdmin={user?.role === "admin"}
              selectedIds={selectedIds}
              onToggleSelect={(id) =>
                setSelectedIds((prev) =>
                  prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
                )
              }
              onToggleSelectAll={(checked) =>
                setSelectedIds(checked ? docs.map((d) => d.id) : [])
              }
              onPreview={(d) => {
                setPreviewInitialPage(1);
                setPreviewDoc(d);
              }}
              onEditPerm={(d) => {
                setPermDoc(d);
                setPermVisibility(d.visibility);
                setPermDept(d.department);
                setPermRoles("");
              }}
              onReprocess={(id) => reprocessMutation.mutate(id)}
              onDelete={(d) => setDeleteTarget(d)}
              onDownload={handleDownload}
              onChatWithDocument={(d) => router.push(`/chat?doc=${encodeURIComponent(d.id)}`)}
              onShareQr={(d) => setShareQrDoc(d)}
              onExportCsv={handleExportCsv}
            />
          )}
        </div>

        {/* Preview Drawer */}
        <Drawer
          open={Boolean(previewDoc)}
          onClose={() => setPreviewDoc(null)}
          title={previewDoc?.filename || "Document preview"}
          subtitle={
            previewDoc ? `${previewDoc.page_count} page(s) · ${previewDoc.status}` : undefined
          }
          className="max-w-xl"
        >
          {previewDoc && (
            <div className="flex h-full flex-col gap-3">
              {previewDoc.coverage_report && (
                <div className="flex flex-wrap gap-2 rounded-lg border border-border bg-surface-subtle px-3 py-2 text-[11px] text-muted-foreground">
                  <span>Pages: {Number(previewDoc.coverage_report.pages ?? previewDoc.page_count ?? 1)}</span>
                  <span>Chunks: {Number(previewDoc.coverage_report.chunks ?? 0)}</span>
                  <span>Tables: {Number(previewDoc.coverage_report.tables ?? 0)}</span>
                  <span>Figures: {Number(previewDoc.coverage_report.figures_analysed ?? 0)}</span>
                  <span>QR: {Number(previewDoc.coverage_report.qr_codes_found ?? 0)}</span>
                  <span>OCR: {Number(previewDoc.coverage_report.ocr_pages ?? 0)}</span>
                  {Number(previewDoc.coverage_report.vision_items_skipped ?? 0) > 0 && (
                    <span className="text-amber-700 dark:text-amber-300">
                      Not analyzed: {Number(previewDoc.coverage_report.vision_items_skipped)}
                    </span>
                  )}
                </div>
              )}
              <div className="flex-1 min-h-0">
                <DocumentViewer
                  documentId={previewDoc.id}
                  filename={previewDoc.filename}
                  mime={previewDoc.mime}
                  pageCount={previewDoc.page_count}
                  initialPage={previewInitialPage}
                  extractedPages={pagesQuery.data ?? []}
                  onShareQr={() => setShareQrDoc(previewDoc)}
                />
              </div>
            </div>
          )}
        </Drawer>

        {/* Permission Dialog */}
        <Dialog
          open={Boolean(permDoc)}
          onClose={() => setPermDoc(null)}
          title={permDoc ? `Permissions: ${permDoc.filename}` : "Edit Permissions"}
          description="Control which departments or roles can search this document."
        >
          {permDoc && (
            <div className="space-y-4">
              <Select
                id="perm-visibility"
                label="Visibility"
                value={permVisibility}
                onChange={(e) =>
                  setPermVisibility(e.target.value as DocumentItem["visibility"])
                }
              >
                <option value="private">Private</option>
                <option value="department">Department</option>
                <option value="company">Company</option>
                <option value="custom_roles">Custom Roles</option>
              </Select>
              <Input
                id="perm-dept"
                label="Department"
                value={permDept}
                onChange={(e) => setPermDept(e.target.value)}
              />
              {permVisibility === "custom_roles" && (
                <Input
                  id="perm-roles"
                  label="Allowed Roles (comma-separated)"
                  placeholder="admin, manager"
                  value={permRoles}
                  onChange={(e) => setPermRoles(e.target.value)}
                />
              )}
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setPermDoc(null)}>
                  Cancel
                </Button>
                <Button
                  type="button"
                  loading={permMutation.isPending}
                  onClick={() => permMutation.mutate(permDoc)}
                >
                  Save changes
                </Button>
              </div>
            </div>
          )}
        </Dialog>

        {/* Delete Confirmation Dialog */}
        <Dialog
          open={Boolean(deleteTarget)}
          onClose={() => setDeleteTarget(null)}
          title="Delete Document"
          description="This permanently removes the file and all indexed vector chunks."
        >
          {deleteTarget && (
            <div className="space-y-4">
              <p className="text-sm text-foreground">
                Are you sure you want to delete{" "}
                <span className="font-semibold">{deleteTarget.filename}</span>?
              </p>
              <div className="flex justify-end gap-2">
                <Button type="button" variant="outline" onClick={() => setDeleteTarget(null)}>
                  Cancel
                </Button>
                <Button
                  type="button"
                  variant="destructive"
                  loading={deleteMutation.isPending}
                  onClick={() => deleteMutation.mutate(deleteTarget.id)}
                >
                  Delete permanently
                </Button>
              </div>
            </div>
          )}
        </Dialog>

        <QrScannerDialog
          open={qrScannerOpen}
          onClose={() => setQrScannerOpen(false)}
        />

        <QrShareDialog
          open={Boolean(shareQrDoc)}
          onClose={() => setShareQrDoc(null)}
          title={shareQrDoc?.filename || "Document"}
          deepLinkPath={shareQrDoc ? `/documents?doc=${shareQrDoc.id}` : "/documents"}
        />
      </AppShell>
    </AuthGuard>
  );
}
