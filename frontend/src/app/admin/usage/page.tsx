"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";

interface UsageStats {
  total_queries: number;
  total_tokens: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
  cache_hit_rate: number;
  daily: Array<{ date: string; queries: number; tokens: number }>;
  unanswered_questions: Array<{ query: string; created_at: string }>;
}

export default function AdminUsagePage() {
  const queryClient = useQueryClient();
  const usageQuery = useQuery({
    queryKey: ["admin-usage"],
    queryFn: () => apiFetch<UsageStats>("/admin/usage"),
  });

  const settingsQuery = useQuery({
    queryKey: ["admin-settings"],
    queryFn: () => apiFetch<{ pii_masking_enabled: boolean }>("/admin/settings"),
  });

  const togglePii = useMutation({
    mutationFn: (enabled: boolean) =>
      apiFetch("/admin/settings", {
        method: "PATCH",
        body: JSON.stringify({ key: "pii_masking_enabled", value: { enabled } }),
      }),
    onSuccess: () => {
      toast.success("PII masking setting updated");
      queryClient.invalidateQueries({ queryKey: ["admin-settings"] });
    },
  });

  const stats = usageQuery.data;
  const piiEnabled = settingsQuery.data?.pii_masking_enabled ?? false;

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold tracking-tight">Usage &amp; Cost</h1>
              <p className="text-sm text-muted-foreground">
                Query volume, token consumption, latency percentiles, and guardrails
              </p>
            </div>
            <Button
              variant={piiEnabled ? "default" : "outline"}
              size="sm"
              onClick={() => togglePii.mutate(!piiEnabled)}
            >
              PII Masking: {piiEnabled ? "ON" : "OFF"}
            </Button>
          </div>

          <div className="grid gap-4 sm:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs text-muted-foreground">Total Queries</CardTitle>
              </CardHeader>
              <CardContent className="text-2xl font-bold">
                {stats?.total_queries ?? 0}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs text-muted-foreground">Total Tokens</CardTitle>
              </CardHeader>
              <CardContent className="text-2xl font-bold">
                {stats?.total_tokens ?? 0}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs text-muted-foreground">Latency p50 / p95</CardTitle>
              </CardHeader>
              <CardContent className="text-2xl font-bold">
                {stats?.latency_p50_ms ?? 0} / {stats?.latency_p95_ms ?? 0} ms
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-xs text-muted-foreground">Cache Hit Rate</CardTitle>
              </CardHeader>
              <CardContent className="text-2xl font-bold">
                {((stats?.cache_hit_rate ?? 0) * 100).toFixed(1)}%
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Daily Queries</CardTitle>
            </CardHeader>
            <CardContent className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stats?.daily ?? []}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" fontSize={12} />
                  <YAxis fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="queries" fill="hsl(var(--primary))" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Unanswered Questions</CardTitle>
            </CardHeader>
            <CardContent>
              {(stats?.unanswered_questions ?? []).length === 0 ? (
                <p className="text-sm text-muted-foreground">No unanswered questions logged.</p>
              ) : (
                <ul className="space-y-2 text-xs">
                  {stats?.unanswered_questions.map((u, idx) => (
                    <li key={idx} className="rounded border p-2">
                      {u.query}
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
