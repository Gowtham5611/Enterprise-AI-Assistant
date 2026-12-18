"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Clock,
  FileText,
  FlaskConical,
  Gauge,
  MessageSquare,
  Plus,
  Upload,
} from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { LazyBarChart } from "@/components/charts/lazy-bar-chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Progress } from "@/components/ui/progress";
import { CardSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { API_BASE_URL, apiFetch } from "@/lib/api";
import { useAuthStore } from "@/store/auth";

interface OverviewData {
  total_documents: number;
  indexed_documents: number;
  total_questions: number;
  processing_queue: Array<{ id: string; filename: string; status: string }>;
  recent_activity: Array<{
    id: string;
    query: string;
    latency_ms: number;
    cache_hit: boolean;
    created_at: string;
  }>;
  top_documents: Array<{
    id: string;
    filename: string;
    department: string;
    status: string;
  }>;
}

interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
}

export default function DashboardPage() {
  const user = useAuthStore((s) => s.user);
  const overviewQuery = useQuery({
    queryKey: ["dashboard-overview"],
    queryFn: () => apiFetch<OverviewData>("/admin/overview"),
  });

  const convsQuery = useQuery({
    queryKey: ["dashboard-conversations"],
    queryFn: () => apiFetch<ConversationSummary[]>("/chat/conversations"),
  });

  const readyQuery = useQuery({
    queryKey: ["system-ready-pill"],
    queryFn: async () => {
      const origin = API_BASE_URL.replace(/\/api\/v1$/, "");
      const res = await fetch(`${origin}/api/ready`);
      if (!res.ok) return { ready: false };
      return (await res.json()) as { ready?: boolean; status?: string };
    },
    retry: false,
  });

  const data = overviewQuery.data;
  const totalDocs = data?.total_documents ?? 0;
  const indexedDocs = data?.indexed_documents ?? 0;
  const indexPct = totalDocs > 0 ? Math.round((indexedDocs / totalDocs) * 100) : 0;

  const recentActivity = Array.isArray(data?.recent_activity) ? data.recent_activity : [];
  const topDocuments = Array.isArray(data?.top_documents) ? data.top_documents : [];
  const processingQueue = Array.isArray(data?.processing_queue) ? data.processing_queue : [];
  const recentConversations = Array.isArray(convsQuery.data) ? convsQuery.data : [];
  const avgLatency =
    recentActivity.length > 0
      ? Math.round(
          recentActivity.reduce((acc, a) => acc + (a.latency_ms || 0), 0) /
            recentActivity.length
        )
      : null;

  const chartData = recentActivity
    .slice(0, 8)
    .reverse()
    .map((item, idx) => ({
      name: `Q${idx + 1}`,
      latency_ms: item.latency_ms,
    }));

  const readyStatus =
    readyQuery.data?.ready === true ||
    readyQuery.data?.status === "ok" ||
    readyQuery.data?.status === "ready"
      ? "operational"
      : readyQuery.isLoading
      ? "waiting"
      : "degraded";

  return (
    <AuthGuard>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Workspace" }, { label: "Dashboard" }]}
            title={`Welcome back, ${user?.name || "Workspace Member"}`}
            description={`${user?.department || "Organization"} · ${user?.role || "member"} access`}
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <StatusChip
                  status={readyStatus}
                  label={
                    readyStatus === "operational"
                      ? "All systems operational"
                      : readyStatus === "waiting"
                      ? "Checking status"
                      : "Degraded"
                  }
                />
                <Link href="/documents">
                  <Button type="button" variant="outline" size="sm">
                    <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                    Upload
                  </Button>
                </Link>
                <Link href="/chat">
                  <Button type="button" size="sm">
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    New Chat
                  </Button>
                </Link>
              </div>
            }
          />

          {/* KPI Grid */}
          {overviewQuery.isLoading ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {Array.from({ length: 4 }).map((_, i) => (
                <CardSkeleton key={i} lines={2} />
              ))}
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Card>
                <CardHeader className="flex flex-row items-center justify-between pb-2">
                  <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Documents
                  </CardTitle>
                  <FileText className="h-4 w-4 text-primary" aria-hidden="true" />
                </CardHeader>
                <CardContent className="space-y-2">
                  <div className="flex items-baseline justify-between">
                    <span className="text-2xl font-bold tracking-tight">{totalDocs}</span>
                    <span className="text-xs font-medium text-muted-foreground">
                      {indexedDocs} indexed ({indexPct}%)
                    </span>
                  </div>
                  <Progress value={indexPct} label="Document index ratio" />
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="flex flex-row items-center justify-between pb-2">
                  <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Questions Asked
                  </CardTitle>
                  <MessageSquare className="h-4 w-4 text-primary" aria-hidden="true" />
                </CardHeader>
                <CardContent>
                  <div className="text-2xl font-bold tracking-tight">
                    {data?.total_questions ?? 0}
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Grounded with page-level citations
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="flex flex-row items-center justify-between pb-2">
                  <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Average Latency
                  </CardTitle>
                  <Gauge className="h-4 w-4 text-primary" aria-hidden="true" />
                </CardHeader>
                <CardContent>
                  <div className="font-mono text-2xl font-bold tracking-tight">
                    {avgLatency !== null ? `${avgLatency} ms` : "—"}
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Across last {recentActivity.length} tracked queries
                  </p>
                </CardContent>
              </Card>

              <Card>
                <CardHeader className="flex flex-row items-center justify-between pb-2">
                  <CardTitle className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    Active Queue
                  </CardTitle>
                  <Clock className="h-4 w-4 text-primary" aria-hidden="true" />
                </CardHeader>
                <CardContent>
                  <div className="text-2xl font-bold tracking-tight">
                    {processingQueue.length}
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {processingQueue.length === 0
                      ? "Pipeline idle & ready"
                      : "Documents currently indexing"}
                  </p>
                </CardContent>
              </Card>
            </div>
          )}

          {/* Chart & Quick Actions */}
          <div className="grid gap-6 lg:grid-cols-3">
            <Card className="lg:col-span-2 min-w-0">
              <CardHeader>
                <CardTitle>Recent Query Latency Trend</CardTitle>
                <CardDescription>
                  End-to-end response duration (ms) for recent workspace queries
                </CardDescription>
              </CardHeader>
              <CardContent>
                {chartData.length === 0 ? (
                  <EmptyState
                    icon={Gauge}
                    title="No query timings recorded yet"
                    description="Ask a question in RAG Chat to observe live end-to-end latency metrics."
                    action={
                      <Link href="/chat">
                        <Button type="button" size="sm">
                          Ask a question
                        </Button>
                      </Link>
                    }
                  />
                ) : (
                  <LazyBarChart
                    data={chartData}
                    xKey="name"
                    series={[
                      {
                        dataKey: "latency_ms",
                        name: "Latency (ms)",
                        color: "hsl(var(--primary))",
                      },
                    ]}
                  />
                )}
              </CardContent>
            </Card>

            <Card className="min-w-0">
              <CardHeader>
                <CardTitle>Quick Actions</CardTitle>
                <CardDescription>Common workflows for your team</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2.5">
                <Link
                  href="/chat"
                  className="flex items-center justify-between rounded-xl border border-border/80 bg-surface-subtle/50 p-3.5 transition-colors hover:border-primary/40 hover:bg-accent"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <MessageSquare className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="text-sm font-medium">Cited RAG Chat</p>
                      <p className="truncate text-xs text-muted-foreground">
                        Ask a question about one document
                      </p>
                    </div>
                  </div>
                  <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                </Link>

                <Link
                  href="/documents"
                  className="flex items-center justify-between rounded-xl border border-border/80 bg-surface-subtle/50 p-3.5 transition-colors hover:border-primary/40 hover:bg-accent"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <Upload className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="text-sm font-medium">Upload Documents</p>
                      <p className="truncate text-xs text-muted-foreground">
                        Index PDF, DOCX, XLSX, CSV
                      </p>
                    </div>
                  </div>
                  <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                </Link>

                <Link
                  href="/research"
                  className="flex items-center justify-between rounded-xl border border-border/80 bg-surface-subtle/50 p-3.5 transition-colors hover:border-primary/40 hover:bg-accent"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <FlaskConical className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                    <div className="min-w-0">
                      <p className="text-sm font-medium">Multi-Agent Research</p>
                      <p className="truncate text-xs text-muted-foreground">
                        Compare files &amp; export reports
                      </p>
                    </div>
                  </div>
                  <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                </Link>
              </CardContent>
            </Card>
          </div>

          {/* Bottom Panels: Recent Documents + Recent Conversations */}
          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="min-w-0">
              <CardHeader className="flex flex-row items-center justify-between gap-2">
                <div>
                  <CardTitle>Recent Documents</CardTitle>
                  <CardDescription>Latest permitted knowledge sources</CardDescription>
                </div>
                <Link href="/documents" className="text-xs font-medium text-primary hover:underline shrink-0">
                  Manage all
                </Link>
              </CardHeader>
              <CardContent>
                {topDocuments.length === 0 ? (
                  <EmptyState
                    icon={FileText}
                    title="No accessible documents"
                    description="Upload PDF, DOCX, or spreadsheet files to start asking questions."
                  />
                ) : (
                  <div className="space-y-2">
                    {topDocuments.map((doc) => (
                      <div
                        key={doc.id}
                        className="flex items-center justify-between gap-3 rounded-lg border border-border/70 px-3 py-2.5 text-xs"
                      >
                        <div className="flex min-w-0 items-center gap-2.5">
                          <FileText className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                          <span className="truncate font-medium">{doc.filename}</span>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          <Badge variant="secondary">{doc.department}</Badge>
                          <StatusChip status={doc.status} />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card className="min-w-0">
              <CardHeader className="flex flex-row items-center justify-between gap-2">
                <div>
                  <CardTitle>Recent Conversations</CardTitle>
                  <CardDescription>Resume recent cited chat threads</CardDescription>
                </div>
                <Link href="/chat" className="text-xs font-medium text-primary hover:underline shrink-0">
                  Open Chat
                </Link>
              </CardHeader>
              <CardContent>
                {recentConversations.length === 0 ? (
                  <EmptyState
                    icon={MessageSquare}
                    title="No conversations yet"
                    description="Start a new thread in Chat to explore your indexed knowledge base."
                  />
                ) : (
                  <div className="space-y-2">
                    {recentConversations.slice(0, 6).map((c) => (
                      <Link
                        key={c.id}
                        href={`/chat/${c.id}`}
                        className="flex items-center justify-between gap-3 rounded-lg border border-border/70 px-3 py-2.5 text-xs transition-colors hover:border-primary/40 hover:bg-accent"
                      >
                        <span className="min-w-0 truncate font-medium text-foreground">
                          {c.title}
                        </span>
                        <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                          {new Date(c.updated_at).toLocaleDateString()}
                        </span>
                      </Link>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
