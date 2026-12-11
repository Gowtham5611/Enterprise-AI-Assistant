"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search, Shield } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import type { DocumentItem } from "@/components/documents/documents-table";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Select } from "@/components/ui/select";
import { TableSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { apiFetch } from "@/lib/api";

export default function AdminPermissionsPage() {
  const queryClient = useQueryClient();
  const [search, setSearch] = React.useState("");
  const docsQuery = useQuery({
    queryKey: ["admin-permissions"],
    queryFn: () => apiFetch<DocumentItem[]>("/admin/permissions"),
  });

  const updatePerm = useMutation({
    mutationFn: ({
      id,
      visibility,
    }: {
      id: string;
      visibility: DocumentItem["visibility"];
    }) =>
      apiFetch(`/documents/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ visibility }),
      }),
    onSuccess: () => {
      toast.success("Document visibility updated");
      queryClient.invalidateQueries({ queryKey: ["admin-permissions"] });
    },
  });

  const filtered = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = docsQuery.data ?? [];
    return q
      ? list.filter(
          (d) =>
            d.filename.toLowerCase().includes(q) ||
            d.department.toLowerCase().includes(q)
        )
      : list;
  }, [docsQuery.data, search]);

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "Permissions" }]}
            title="Document Permissions"
            description="Audit and enforce document visibility boundaries across teams and roles."
          />

          <Card>
            <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-3">
              <div>
                <CardTitle>All Documents</CardTitle>
                <CardDescription>
                  Changes immediately invalidate permission-scoped cache entries
                </CardDescription>
              </div>
              <div className="relative w-full sm:w-64">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  aria-label="Filter permissions by file or department"
                  placeholder="Filter file or department..."
                  className="h-9 pl-9 text-xs"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
              </div>
            </CardHeader>
            <CardContent>
              {docsQuery.isLoading ? (
                <TableSkeleton rows={5} cols={4} />
              ) : filtered.length === 0 ? (
                <EmptyState
                  icon={Shield}
                  title="No matching documents"
                  description="Try clearing your search filter."
                />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Filename</TableHead>
                      <TableHead>Department</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Visibility</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {filtered.map((d) => (
                      <TableRow key={d.id}>
                        <TableCell className="font-medium">{d.filename}</TableCell>
                        <TableCell>{d.department}</TableCell>
                        <TableCell>
                          <StatusChip status={d.status} />
                        </TableCell>
                        <TableCell className="min-w-[150px]">
                          <Select
                            aria-label={`Visibility for ${d.filename}`}
                            className="h-8 text-xs"
                            value={d.visibility}
                            onChange={(e) =>
                              updatePerm.mutate({
                                id: d.id,
                                visibility: e.target.value as DocumentItem["visibility"],
                              })
                            }
                          >
                            <option value="private">private</option>
                            <option value="department">department</option>
                            <option value="company">company</option>
                            <option value="custom_roles">custom_roles</option>
                          </Select>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
