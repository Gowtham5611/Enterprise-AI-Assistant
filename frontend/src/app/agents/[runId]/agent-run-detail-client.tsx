"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2 } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
          <div className="flex items-center gap-3">
            <Link
              href="/agents"
              className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to Agents
            </Link>
          </div>

          {runQuery.isLoading || !run ? (
            <div className="h-40 animate-pulse rounded-lg bg-muted" />
          ) : (
            <>
              <div className="flex items-start justify-between gap-4">
                <div>
                  <h1 className="text-xl font-bold">{run.task}</h1>
                  <p className="text-xs text-muted-foreground">
                    Run {run.id} · {new Date(run.created_at).toLocaleString()}
                  </p>
                </div>
                <Badge variant={run.status === "completed" ? "success" : "secondary"}>
                  {run.status}
                </Badge>
              </div>

              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Step Trace</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  {run.steps.map((s, i) => (
                    <div key={i} className="rounded-md border p-3 text-xs space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="flex items-center gap-1.5 font-semibold capitalize">
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
                          {s.agent}
                        </span>
                        <Badge variant="outline">{s.duration_ms ?? 0} ms</Badge>
                      </div>
                      {s.output_summary && (
                        <p className="text-muted-foreground">{s.output_summary}</p>
                      )}
                      {s.code && (
                        <pre className="overflow-x-auto rounded bg-muted p-2 font-mono text-[11px]">
                          {s.code}
                        </pre>
                      )}
                    </div>
                  ))}
                </CardContent>
              </Card>

              {run.result?.markdown && (
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">
                      {run.result.title || "Output"}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="prose prose-sm dark:prose-invert max-w-none">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>
                      {run.result.markdown}
                    </ReactMarkdown>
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
