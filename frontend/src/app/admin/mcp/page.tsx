"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Server } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl font-bold tracking-tight">MCP Servers</h1>
              <p className="text-sm text-muted-foreground">
                Configured Model Context Protocol servers and tool invocation audit logs
              </p>
            </div>
            <Button
              size="sm"
              onClick={() => testTool.mutate()}
              disabled={testTool.isPending}
            >
              <Play className="mr-1.5 h-3.5 w-3.5" />
              Test Internal MCP Tool
            </Button>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            {(serversQuery.data ?? []).map((s) => (
              <Card key={s.name}>
                <CardHeader className="flex flex-row items-center justify-between pb-2">
                  <CardTitle className="flex items-center gap-2 text-sm">
                    <Server className="h-4 w-4 text-primary" />
                    {s.name}
                  </CardTitle>
                  <Badge variant={s.enabled ? "success" : "secondary"}>
                    {s.enabled ? "Enabled" : "Disabled"}
                  </Badge>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground space-y-1">
                  <p>Transport: {s.transport}</p>
                  <p>{s.description}</p>
                </CardContent>
              </Card>
            ))}
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Tool Call Logs</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b uppercase text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-4">Server</th>
                    <th className="py-2 pr-4">Tool</th>
                    <th className="py-2 pr-4">Status</th>
                    <th className="py-2 pr-4">Latency</th>
                    <th className="py-2">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(logsQuery.data ?? []).map((l) => (
                    <tr key={l.id}>
                      <td className="py-2.5 pr-4 font-medium">{l.server_name}</td>
                      <td className="py-2.5 pr-4">{l.tool_name}</td>
                      <td className="py-2.5 pr-4">
                        <Badge variant={l.status === "success" ? "success" : "destructive"}>
                          {l.status}
                        </Badge>
                      </td>
                      <td className="py-2.5 pr-4">{l.latency_ms} ms</td>
                      <td className="py-2.5 text-muted-foreground">
                        {new Date(l.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
