"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
import type { DocumentItem } from "@/components/documents/documents-table";

export default function AdminPermissionsPage() {
  const queryClient = useQueryClient();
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

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Document Permissions</h1>
            <p className="text-sm text-muted-foreground">
              Audit and override visibility rules across all company documents
            </p>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">All Documents</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b text-xs uppercase text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-4">Filename</th>
                      <th className="py-2 pr-4">Department</th>
                      <th className="py-2 pr-4">Status</th>
                      <th className="py-2">Visibility</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {(docsQuery.data ?? []).map((d) => (
                      <tr key={d.id}>
                        <td className="py-3 pr-4 font-medium">{d.filename}</td>
                        <td className="py-3 pr-4">{d.department}</td>
                        <td className="py-3 pr-4">
                          <Badge variant={d.status === "indexed" ? "success" : "secondary"}>
                            {d.status}
                          </Badge>
                        </td>
                        <td className="py-3">
                          <select
                            className="h-8 rounded border border-input bg-background px-2 text-xs"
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
                          </select>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
