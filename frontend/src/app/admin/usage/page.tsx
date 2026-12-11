"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { LazyBarChart } from "@/components/charts/lazy-bar-chart";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { CardSkeleton } from "@/components/ui/skeleton";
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
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "Usage & Metrics" }]}
            title="Usage & Metrics"
            description="Query volume, token throughput, latency percentiles, and privacy guardrails."
            actions={
              <Button
                type="button"
                variant={piiEnabled ? "default" : "outline"}
                size="sm"
                onClick={() => togglePii.mutate(!piiEnabled)}
              >
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                PII Masking: {piiEnabled ? "ON" : "OFF"}
              </Button>
            }
          />

          {usageQuery.isLoading ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {Array.from({ length: 4 }).map((_, i) => (
                <CardSkeleton key={i} lines={1} />
              ))}
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Total Queries
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-2xl font-bold tracking-tight">
                  {stats?.total_queries ?? 0}
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Total Tokens
                  </CardTitle>
                </CardHeader>
                <CardContent className="font-mono text-2xl font-bold tracking-tight">
                  {(stats?.total_tokens ?? 0).toLocaleString()}
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Latency p50 / p95
                  </CardTitle>
                </CardHeader>
                <CardContent className="font-mono text-2xl font-bold tracking-tight">
                  {stats?.latency_p50_ms ?? 0} / {stats?.latency_p95_ms ?? 0} ms
                </CardContent>
              </Card>
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Cache Hit Rate
                  </CardTitle>
                </CardHeader>
                <CardContent className="text-2xl font-bold tracking-tight">
                  {((stats?.cache_hit_rate ?? 0) * 100).toFixed(1)}%
                </CardContent>
              </Card>
            </div>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Daily Queries</CardTitle>
              <CardDescription>Daily workspace query volume across tracked periods</CardDescription>
            </CardHeader>
            <CardContent>
              {(stats?.daily ?? []).length === 0 ? (
                <EmptyState
                  icon={BarChart3}
                  title="No daily usage data"
                  description="Query metrics appear here once workspace activity is logged."
                />
              ) : (
                <LazyBarChart
                  data={stats?.daily ?? []}
                  xKey="date"
                  series={[
                    { dataKey: "queries", name: "Queries", color: "hsl(var(--primary))" },
                  ]}
                />
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Unanswered Questions</CardTitle>
              <CardDescription>
                Queries refused due to missing document evidence — ideal candidates for new knowledge sources
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-2">
              {(stats?.unanswered_questions ?? []).length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  All user questions were answered from available documents.
                </p>
              ) : (
                stats?.unanswered_questions.map((u, idx) => (
                  <div
                    key={idx}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/70 px-3.5 py-2.5 text-xs"
                  >
                    <span className="font-medium text-foreground">{u.query}</span>
                    <span className="font-mono text-muted-foreground">
                      {new Date(u.created_at).toLocaleString()}
                    </span>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
