"use client";

import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";

interface ErrorData {
  documents: Array<{ id: string; filename: string; error: string; at: string }>;
  agents: Array<{ id: string; task: string; error: string; at: string }>;
  mcp: Array<{ id: string; server: string; tool: string; error: string; at: string }>;
}

export default function AdminErrorsPage() {
  const errQuery = useQuery({
    queryKey: ["admin-errors"],
    queryFn: () => apiFetch<ErrorData>("/admin/errors"),
  });
  const data = errQuery.data;

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Error Log Viewer</h1>
            <p className="text-sm text-muted-foreground">
              Failed ingestions, agent exceptions, and MCP tool errors
            </p>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Document Failures</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {(data?.documents ?? []).length === 0 ? (
                  <p className="text-muted-foreground">No failed documents.</p>
                ) : (
                  data?.documents.map((d) => (
                    <div key={d.id} className="rounded border p-2">
                      <p className="font-semibold">{d.filename}</p>
                      <p className="text-destructive">{d.error}</p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Agent Failures</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {(data?.agents ?? []).length === 0 ? (
                  <p className="text-muted-foreground">No failed agent runs.</p>
                ) : (
                  data?.agents.map((a) => (
                    <div key={a.id} className="rounded border p-2">
                      <p className="font-semibold">{a.task}</p>
                      <p className="text-destructive">{a.error}</p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">MCP Errors</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {(data?.mcp ?? []).length === 0 ? (
                  <p className="text-muted-foreground">No MCP errors.</p>
                ) : (
                  data?.mcp.map((m) => (
                    <div key={m.id} className="rounded border p-2">
                      <p className="font-semibold">
                        {m.server} / {m.tool}
                      </p>
                      <p className="text-destructive">{m.error}</p>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
