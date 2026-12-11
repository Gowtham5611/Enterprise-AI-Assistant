"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, Clock } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { MarkdownContent } from "@/components/markdown-content";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { CardSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { apiFetch } from "@/lib/api";

interface AgentRunDetail {
  id: string;
  agent_type: string;
  task: string;
  status: string;
  steps: Array<{
    agent: string;
    status: string;
    duration_ms?: number;
    output_summary?: string;
    code?: string;
    result?: unknown;
  }>;
  result?: {
    title?: string;
    markdown?: string;
    code?: string;
    computed?: unknown;
    citations?: Array<{ filename: string; page: number }>;
  };
  created_at: string;
}

export function AgentRunDetailClient({ runId }: { runId: string }) {
  const pathname = usePathname();
  const resolvedRunId = React.useMemo(() => {
    if (runId && runId !== "index") return runId;
    if (pathname && pathname.startsWith("/agents/")) {
      const seg = pathname.slice("/agents/".length).split("/")[0];
      if (seg && seg !== "index") return seg;
    }
    return runId;
  }, [runId, pathname]);

  const runQuery = useQuery({
    queryKey: ["agent-run", resolvedRunId],
    enabled: Boolean(resolvedRunId && resolvedRunId !== "index"),
    queryFn: () => apiFetch<AgentRunDetail>(`/agents/runs/${resolvedRunId}`),
  });

  const run = runQuery.data;

  return (
    <AuthGuard>
      <AppShell>
        <div className="space-y-6">
          <Link
            href="/agents"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Agents
          </Link>

          {runQuery.isLoading || !run ? (
            <div className="space-y-4">
              <CardSkeleton lines={3} />
              <CardSkeleton lines={4} />
            </div>
          ) : (
            <>
              <PageHeader
                breadcrumbs={[
                  { label: "Agents", href: "/agents" },
                  { label: run.id.slice(0, 8) },
                ]}
                title={run.task}
                description={`Run ${run.id} · ${new Date(run.created_at).toLocaleString()}`}
                actions={<StatusChip status={run.status} />}
              />

              <Card>
                <CardHeader>
                  <CardTitle>Step Trace</CardTitle>
                  <CardDescription>Execution timeline and sandboxed tool code</CardDescription>
                </CardHeader>
                <CardContent>
                  <ol className="relative space-y-3 border-l-2 border-border pl-5 ml-2">
                    {run.steps.map((s, i) => (
                      <li
                        key={i}
                        className="relative rounded-xl border border-border/80 bg-surface-subtle/40 p-3.5 text-xs space-y-2"
                      >
                        <span
                          aria-hidden="true"
                          className="absolute -left-[29px] top-3.5 flex h-5 w-5 items-center justify-center rounded-full bg-card ring-2 ring-border"
                        >
                          {s.status === "completed" ? (
                            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                          ) : (
                            <Clock className="h-3.5 w-3.5 text-amber-600" />
                          )}
                        </span>
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold capitalize text-foreground">{s.agent}</span>
                          <Badge variant="outline" className="font-mono text-[11px]">
                            {s.duration_ms ?? 0} ms
                          </Badge>
                        </div>
                        {s.output_summary && (
                          <p className="text-muted-foreground leading-relaxed">{s.output_summary}</p>
                        )}
                        {s.code && (
                          <pre className="overflow-x-auto rounded-lg border border-border/70 bg-card p-2.5 font-mono text-[11px]">
                            {s.code}
                          </pre>
                        )}
                      </li>
                    ))}
                  </ol>
                </CardContent>
              </Card>

              {run.result?.markdown && (
                <Card>
                  <CardHeader>
                    <CardTitle>{run.result.title || "Output"}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <MarkdownContent content={run.result.markdown} />
                  </CardContent>
                </Card>
              )}
            </>
          )}
        </div>
      </AppShell>
    </AuthGuard>
  );
}
