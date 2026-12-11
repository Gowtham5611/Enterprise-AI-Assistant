"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Server } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { TableSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { apiFetch } from "@/lib/api";

interface McpServerItem {
  name: string;
  transport: string;
  enabled: boolean;
  description: string;
}

interface McpLogItem {
  id: string;
  server_name: string;
  tool_name: string;
  status: string;
  latency_ms: number;
  error?: string | null;
  created_at: string;
}

export default function AdminMcpPage() {
  const queryClient = useQueryClient();

  const serversQuery = useQuery({
    queryKey: ["admin-mcp-servers"],
    queryFn: () => apiFetch<McpServerItem[]>("/admin/mcp/servers"),
  });

  const logsQuery = useQuery({
    queryKey: ["admin-mcp-logs"],
    queryFn: () => apiFetch<McpLogItem[]>("/admin/mcp/logs"),
  });

  const testTool = useMutation({
    mutationFn: () => apiFetch("/admin/mcp/test", { method: "POST" }),
    onSuccess: () => {
      toast.success("MCP tool executed and logged");
      queryClient.invalidateQueries({ queryKey: ["admin-mcp-logs"] });
    },
  });

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "MCP Servers" }]}
            title="MCP Servers"
            description="Configured Model Context Protocol servers and tool invocation audit logs."
            actions={
              <Button
                type="button"
                size="sm"
                onClick={() => testTool.mutate()}
                loading={testTool.isPending}
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                Test Internal MCP Tool
              </Button>
            }
          />

          <div className="grid gap-4 sm:grid-cols-3">
            {(serversQuery.data ?? []).map((s) => (
              <Card key={s.name}>
                <CardHeader className="flex flex-row items-center justify-between gap-2 pb-2">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <Server className="h-4 w-4 text-primary" aria-hidden="true" />
                    {s.name}
                  </CardTitle>
                  <StatusChip
                    status={s.enabled ? "active" : "inactive"}
                    label={s.enabled ? "Enabled" : "Disabled"}
                  />
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground space-y-1">
                  <p>
                    Transport: <span className="font-mono text-foreground">{s.transport}</span>
                  </p>
                  <p>{s.description}</p>
                </CardContent>
              </Card>
            ))}
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Tool Call Logs</CardTitle>
            </CardHeader>
            <CardContent>
              {logsQuery.isLoading ? (
                <TableSkeleton rows={4} cols={5} />
              ) : (logsQuery.data ?? []).length === 0 ? (
                <EmptyState
                  icon={Server}
                  title="No MCP calls logged yet"
                  description="Invoke an internal tool or run a research workflow to view audit entries."
                />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Server</TableHead>
                      <TableHead>Tool</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Latency</TableHead>
                      <TableHead>Timestamp</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(logsQuery.data ?? []).map((l) => (
                      <TableRow key={l.id}>
                        <TableCell className="font-medium">{l.server_name}</TableCell>
                        <TableCell className="font-mono text-xs">{l.tool_name}</TableCell>
                        <TableCell>
                          <StatusChip status={l.status} />
                        </TableCell>
                        <TableCell className="font-mono text-xs">{l.latency_ms} ms</TableCell>
                        <TableCell className="font-mono text-xs text-muted-foreground">
                          {new Date(l.created_at).toLocaleString()}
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
