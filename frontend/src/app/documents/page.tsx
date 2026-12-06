"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search, Upload, X } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import {
  DocumentsTable,
  type DocumentItem,
} from "@/components/documents/documents-table";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { API_BASE_URL, ApiClientError, apiFetch } from "@/lib/api";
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

export default function DocumentsPage() {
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
  const [uploading, setUploading] = React.useState(false);
  const [dragOver, setDragOver] = React.useState(false);

  const [previewDoc, setPreviewDoc] = React.useState<DocumentItem | null>(null);
  const [permDoc, setPermDoc] = React.useState<DocumentItem | null>(null);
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
        ["queued", "parsing", "chunking", "embedding"].includes(d.status)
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
    setUploading(true);
    try {
      const fd = new FormData();
      Array.from(fileList).forEach((f) => fd.append("files", f));
      fd.append("visibility", visibility);
      fd.append("folder", uploadFolder || "/");
      fd.append("tags", uploadTags);
      await apiFetch<DocumentItem[]>("/documents/upload", {
        method: "POST",
        body: fd,
      });
      toast.success(`Uploaded ${fileList.length} file(s)`);
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    } catch (err) {
      toast.error(err instanceof ApiClientError ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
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
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
    onError: (err) => {
      toast.error(err instanceof ApiClientError ? err.message : "Delete failed");
    },
  });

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

  return (
    <AuthGuard>
      <AppShell>
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Documents</h1>
            <p className="text-sm text-muted-foreground">
              Upload PDF, DOCX, XLSX, CSV, TXT, or MD files and manage access permissions
            </p>
          </div>

          {/* Upload Dropzone */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Upload Documents</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="text-xs font-medium text-muted-foreground">
                    Visibility
                  </label>
                  <select
                    className="mt-1 flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                    value={visibility}
                    onChange={(e) =>
                      setVisibility(e.target.value as DocumentItem["visibility"])
                    }
                  >
                    <option value="company">Company-wide</option>
                    <option value="department">Department only</option>
                    <option value="private">Private</option>
                    <option value="custom_roles">Custom roles</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs font-medium text-muted-foreground">
                    Folder
                  </label>
                  <Input
                    className="mt-1"
                    value={uploadFolder}
                    onChange={(e) => setUploadFolder(e.target.value)}
                    placeholder="/policies"
                  />
                </div>
                <div>
                  <label className="text-xs font-medium text-muted-foreground">
                    Tags (comma-separated)
                  </label>
                  <Input
                    className="mt-1"
                    value={uploadTags}
                    onChange={(e) => setUploadTags(e.target.value)}
                    placeholder="hr, 2026"
                  />
                </div>
              </div>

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
                className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 transition-colors ${
                  dragOver ? "border-primary bg-primary/5" : "border-border hover:border-primary/50"
                }`}
              >
                <Upload className="mb-2 h-8 w-8 text-muted-foreground" />
                <span className="text-sm font-medium">
                  {uploading
                    ? "Uploading..."
                    : "Drag & drop files here, or click to select"}
                </span>
                <span className="mt-1 text-xs text-muted-foreground">
                  PDF, DOCX, XLSX, CSV, TXT, MD up to 50 MB
                </span>
                <input
                  type="file"
                  multiple
                  className="hidden"
                  accept=".pdf,.docx,.xlsx,.xls,.csv,.txt,.md"
                  onChange={(e) => handleUploadFiles(e.target.files)}
                  disabled={uploading}
                />
              </label>
            </CardContent>
          </Card>

          {/* Filters */}
          <div className="grid gap-3 sm:grid-cols-4">
            <div className="relative">
              <Search className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
              <Input
                className="pl-9"
                placeholder="Search filename..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <select
              className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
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
            </select>
            <Input
              placeholder="Filter folder..."
              value={folderFilter}
              onChange={(e) => setFolderFilter(e.target.value)}
            />
            <Input
              placeholder="Filter tag..."
              value={tagFilter}
              onChange={(e) => setTagFilter(e.target.value)}
            />
          </div>

          {/* Table */}
          {docsQuery.isLoading ? (
            <div className="h-40 animate-pulse rounded-lg bg-muted" />
          ) : (
            <DocumentsTable
              docs={docsQuery.data?.items ?? []}
              isAdmin={user?.role === "admin"}
              onPreview={(d) => setPreviewDoc(d)}
              onEditPerm={(d) => {
                setPermDoc(d);
                setPermVisibility(d.visibility);
                setPermDept(d.department);
                setPermRoles("");
              }}
              onReprocess={(id) => reprocessMutation.mutate(id)}
              onDelete={(d) => {
                if (window.confirm(`Delete "${d.filename}" permanently?`)) {
                  deleteMutation.mutate(d.id);
                }
              }}
              onDownload={handleDownload}
            />
          )}
        </div>

        {/* Preview Drawer */}
        {previewDoc && (
          <div className="fixed inset-0 z-50 flex justify-end bg-black/40">
            <div className="flex h-full w-full max-w-xl flex-col bg-card p-6 shadow-xl">
              <div className="flex items-center justify-between border-b pb-4">
                <div>
                  <h2 className="font-semibold">{previewDoc.filename}</h2>
                  <p className="text-xs text-muted-foreground">
                    {previewDoc.page_count} page(s) · {previewDoc.status}
                  </p>
                  {previewDoc.coverage_report && (
                    <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-muted-foreground">
                      <span>Pages: {previewDoc.coverage_report.pages ?? previewDoc.page_count}</span>
                      <span>Chunks: {previewDoc.coverage_report.chunks ?? 0}</span>
                      <span>Tables: {previewDoc.coverage_report.tables ?? 0}</span>
                      <span>Figures: {previewDoc.coverage_report.figures_analysed ?? 0}</span>
                      <span>KV: {previewDoc.coverage_report.kv_records ?? 0}</span>
                      <span>OCR: {previewDoc.coverage_report.ocr_pages ?? 0}</span>
                    </div>
                  )}
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setPreviewDoc(null)}
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
              <div className="mt-4 flex-1 space-y-4 overflow-y-auto">
                {pagesQuery.isLoading && (
                  <p className="text-sm text-muted-foreground">Loading pages...</p>
                )}
                {pagesQuery.data?.map((p) => (
                  <div key={p.page} className="rounded-md border p-3">
                    <div className="mb-1 text-xs font-semibold text-primary">
                      Page {p.page}
                      {p.section_title ? ` — ${p.section_title}` : ""}
                    </div>
                    <pre className="whitespace-pre-wrap font-sans text-xs text-muted-foreground">
                      {p.text}
                    </pre>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Permission Dialog */}
        {permDoc && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
            <Card className="w-full max-w-md">
              <CardHeader>
                <CardTitle className="text-base">
                  Permissions: {permDoc.filename}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div>
                  <label className="text-xs font-medium">Visibility</label>
                  <select
                    className="mt-1 flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                    value={permVisibility}
                    onChange={(e) =>
                      setPermVisibility(e.target.value as DocumentItem["visibility"])
                    }
                  >
                    <option value="private">Private</option>
                    <option value="department">Department</option>
                    <option value="company">Company</option>
                    <option value="custom_roles">Custom Roles</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs font-medium">Department</label>
                  <Input
                    className="mt-1"
                    value={permDept}
                    onChange={(e) => setPermDept(e.target.value)}
                  />
                </div>
                {permVisibility === "custom_roles" && (
                  <div>
                    <label className="text-xs font-medium">
                      Allowed Roles (comma-separated)
                    </label>
                    <Input
                      className="mt-1"
                      placeholder="admin, manager"
                      value={permRoles}
                      onChange={(e) => setPermRoles(e.target.value)}
                    />
                  </div>
                )}
                <div className="flex justify-end gap-2">
                  <Button variant="outline" onClick={() => setPermDoc(null)}>
                    Cancel
                  </Button>
                  <Button
                    onClick={() => permMutation.mutate(permDoc)}
                    disabled={permMutation.isPending}
                  >
                    Save
                  </Button>
                </div>
              </CardContent>
            </Card>
          </div>
        )}
      </AppShell>
    </AuthGuard>
  );
}
