"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { CardSkeleton } from "@/components/ui/skeleton";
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
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "Errors" }]}
            title="Error Log Viewer"
            description="Failed ingestions, agent exceptions, and MCP tool invocation faults."
          />

          {errQuery.isLoading ? (
            <div className="grid gap-6 lg:grid-cols-3">
              {Array.from({ length: 3 }).map((_, i) => (
                <CardSkeleton key={i} lines={3} />
              ))}
            </div>
          ) : (
            <div className="grid gap-6 lg:grid-cols-3">
              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-destructive" aria-hidden="true" />
                    Document Failures
                  </CardTitle>
                  <CardDescription>{(data?.documents ?? []).length} event(s)</CardDescription>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {(data?.documents ?? []).length === 0 ? (
                    <EmptyState
                      icon={CheckCircle2}
                      title="No document errors"
                      description="All recent ingestions completed cleanly."
                    />
                  ) : (
                    data?.documents.map((d) => (
                      <div key={d.id} className="rounded-lg border border-destructive/30 bg-destructive/5 p-3">
                        <p className="font-semibold text-foreground">{d.filename}</p>
                        <p className="mt-1 text-destructive break-words">{d.error}</p>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-destructive" aria-hidden="true" />
                    Agent Failures
                  </CardTitle>
                  <CardDescription>{(data?.agents ?? []).length} event(s)</CardDescription>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {(data?.agents ?? []).length === 0 ? (
                    <EmptyState
                      icon={CheckCircle2}
                      title="No agent errors"
                      description="No multi-agent execution failures logged."
                    />
                  ) : (
                    data?.agents.map((a) => (
                      <div key={a.id} className="rounded-lg border border-destructive/30 bg-destructive/5 p-3">
                        <p className="font-semibold text-foreground">{a.task}</p>
                        <p className="mt-1 text-destructive break-words">{a.error}</p>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-destructive" aria-hidden="true" />
                    MCP Errors
                  </CardTitle>
                  <CardDescription>{(data?.mcp ?? []).length} event(s)</CardDescription>
                </CardHeader>
                <CardContent className="space-y-2 text-xs">
                  {(data?.mcp ?? []).length === 0 ? (
                    <EmptyState
                      icon={CheckCircle2}
                      title="No MCP errors"
                      description="All tool calls returned cleanly."
                    />
                  ) : (
                    data?.mcp.map((m) => (
                      <div key={m.id} className="rounded-lg border border-destructive/30 bg-destructive/5 p-3">
                        <p className="font-semibold text-foreground">
                          {m.server} / {m.tool}
                        </p>
                        <p className="mt-1 text-destructive break-words">{m.error}</p>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>
            </div>
          )}
        </div>
      </AppShell>
    </AuthGuard>
  );
}
