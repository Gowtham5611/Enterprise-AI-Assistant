"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Clock, Download, FlaskConical, Play } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { API_BASE_URL, apiFetch, jobsApi } from "@/lib/api";
import { useAuthStore } from "@/store/auth";
import type { DocumentItem } from "@/components/documents/documents-table";

interface StepLog {
  agent: string;
  status: string;
  duration_ms?: number;
  output_summary?: string;
  code?: string;
}

interface ReportResult {
  title?: string;
  markdown?: string;
  citations?: Array<{ filename: string; page: number }>;
  code?: string;
  computed?: unknown;
}

export default function ResearchPage() {
  const accessToken = useAuthStore((s) => s.accessToken);
  const [selectedIds, setSelectedIds] = React.useState<string[]>([]);
  const [action, setAction] = React.useState<"report" | "compare" | "summarize">("report");
  const [topic, setTopic] = React.useState("Analyze the annual report and summarize revenue growth");
  const [running, setRunning] = React.useState(false);
  const [steps, setSteps] = React.useState<StepLog[]>([]);
  const [runId, setRunId] = React.useState<string | null>(null);
  const [result, setResult] = React.useState<ReportResult | null>(null);

  const docsQuery = useQuery({
    queryKey: ["documents-research"],
    queryFn: () =>
      apiFetch<{ items: DocumentItem[] }>("/documents?status=indexed&page_size=50"),
  });

  const toggleDoc = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const runResearch = async () => {
    setRunning(true);
    setSteps([]);
    setResult(null);
    setRunId(null);

    try {
      const endpoint = `/research/${action}`;
      const res = await fetch(`${API_BASE_URL}${endpoint}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        },
        body: JSON.stringify({
          document_ids: selectedIds,
          topic,
          stream: !window.location.hostname.endsWith(".cloudfront.net"),
        }),
      });
      if (!res.ok) {
        throw new Error(`Research failed (${res.status})`);
      }

      const ct = res.headers.get("content-type") || "";
      if (ct.includes("application/json")) {
        const queued = (await res.json()) as {
          id?: string;
          job_id?: string;
          status?: string;
          steps?: StepLog[];
          result?: ReportResult;
        };
        const jid = queued.job_id || queued.id;
        if (jid) setRunId(jid);
        if (queued.status === "completed" && queued.result) {
          setSteps(queued.steps || []);
          setResult(queued.result);
          toast.success("Research report completed");
          return;
        }
        if (jid) {
          for (let i = 0; i < 120; i++) {
            await new Promise((r) => setTimeout(r, 2000));
            const job = await jobsApi.get(jid);
            if (job.status === "READY") {
              setResult((job.result as ReportResult) || {});
              toast.success("Research report completed");
              return;
            }
            if (job.status === "FAILED") {
              throw new Error(job.error || "Report generation failed");
            }
          }
          throw new Error("Timed out waiting for async report job");
        }
      }

      if (!res.body) {
        throw new Error("Empty response stream");
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const rawLine of lines) {
          const line = rawLine.trimEnd();
          if (line.startsWith("event: ")) {
            currentEvent = line.slice(7).trim();
          } else if (line.startsWith("data: ")) {
            const payload = JSON.parse(line.slice(6));
            if (currentEvent === "step_started") {
              setRunId(payload.run_id);
            } else if (currentEvent === "step_finished") {
              setSteps(payload.steps || []);
            } else if (currentEvent === "final") {
              setRunId(payload.run_id);
              setSteps(payload.steps || []);
              setResult(payload.result || {});
              toast.success("Research report completed");
            } else if (currentEvent === "error") {
              toast.error(payload.message || "Agent error");
            }
          }
        }
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to run research");
    } finally {
      setRunning(false);
    }
  };

  const downloadReport = async (fmt: "docx" | "pdf") => {
    if (!runId) return;
    const res = await fetch(`${API_BASE_URL}/reports/${runId}/download?format=${fmt}`, {
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    });
    if (!res.ok) {
      toast.error("Download failed");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `research-report.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <AuthGuard>
      <AppShell>
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Research Assistant</h1>
            <p className="text-sm text-muted-foreground">
              Select documents, run multi-agent analysis, and export DOCX or PDF reports
            </p>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            {/* Configuration */}
            <Card className="lg:col-span-1">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <FlaskConical className="h-4 w-4 text-primary" />
                  Task Setup
                </CardTitle>
                <CardDescription>Pick documents and research action</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div>
                  <label className="text-xs font-medium">Action</label>
                  <select
                    className="mt-1 flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm"
                    value={action}
                    onChange={(e) =>
                      setAction(e.target.value as "report" | "compare" | "summarize")
                    }
                  >
                    <option value="report">Generate Report</option>
                    <option value="compare">Compare Documents</option>
                    <option value="summarize">Summarize &amp; Key Info</option>
                  </select>
                </div>

                <div>
                  <label className="text-xs font-medium">Research Prompt</label>
                  <Input
                    className="mt-1"
                    value={topic}
                    onChange={(e) => setTopic(e.target.value)}
                  />
                </div>

                <div>
                  <label className="text-xs font-medium">
                    Documents ({selectedIds.length} selected, empty = all accessible)
                  </label>
                  <div className="mt-1 max-h-48 space-y-1.5 overflow-y-auto rounded-md border p-2">
                    {(docsQuery.data?.items ?? []).map((doc) => (
                      <label
                        key={doc.id}
                        className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-xs hover:bg-accent"
                      >
                        <input
                          type="checkbox"
                          checked={selectedIds.includes(doc.id)}
                          onChange={() => toggleDoc(doc.id)}
                        />
                        <span className="truncate">{doc.filename}</span>
                      </label>
                    ))}
                  </div>
                </div>

                <Button
                  className="w-full gap-2"
                  onClick={runResearch}
                  disabled={running || !topic.trim()}
                >
                  <Play className="h-4 w-4" />
                  {running ? "Running Multi-Agent Graph..." : "Run Research"}
                </Button>
              </CardContent>
            </Card>

            {/* Timeline & Report */}
            <div className="space-y-6 lg:col-span-2">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Agent Execution Timeline</CardTitle>
                </CardHeader>
                <CardContent>
                  {steps.length === 0 ? (
                    <p className="text-sm text-muted-foreground">
                      {running
                        ? "Supervisor initializing agents..."
                        : "Start a research task to view live agent steps."}
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {steps.map((s, idx) => (
                        <div
                          key={`${s.agent}-${idx}`}
                          className="flex items-start justify-between rounded-md border p-3 text-xs"
                        >
                          <div className="flex items-start gap-2">
                            {s.status === "completed" ? (
                              <CheckCircle2 className="mt-0.5 h-4 w-4 text-emerald-500" />
                            ) : (
                              <Clock className="mt-0.5 h-4 w-4 text-amber-500" />
                            )}
                            <div>
                              <p className="font-semibold capitalize">{s.agent}</p>
                              {s.output_summary && (
                                <p className="text-muted-foreground">{s.output_summary}</p>
                              )}
                            </div>
                          </div>
                          <Badge variant="outline">{s.duration_ms ?? 0} ms</Badge>
                        </div>
                      ))}
                    </div>
                  )}
                </CardContent>
              </Card>

              {result && (
                <Card>
                  <CardHeader className="flex flex-row items-center justify-between">
                    <CardTitle className="text-base">
                      {result.title || "Final Report"}
                    </CardTitle>
                    {runId && (
                      <div className="flex gap-2">
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => downloadReport("docx")}
                        >
                          <Download className="mr-1.5 h-3.5 w-3.5" />
                          DOCX
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => downloadReport("pdf")}
                        >
                          <Download className="mr-1.5 h-3.5 w-3.5" />
                          PDF
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            const blob = new Blob([result.markdown || ""], {
                              type: "text/markdown;charset=utf-8",
                            });
                            const url = URL.createObjectURL(blob);
                            const a = document.createElement("a");
                            a.href = url;
                            a.download = "research-report.md";
                            a.click();
                            URL.revokeObjectURL(url);
                          }}
                        >
                          <Download className="mr-1.5 h-3.5 w-3.5" />
                          Markdown
                        </Button>
                      </div>
                    )}
                  </CardHeader>
                  <CardContent>
                    <div className="prose prose-sm dark:prose-invert max-w-none">
                      <ReactMarkdown
                        remarkPlugins={[remarkGfm]}
                        components={{
                          table: ({ children }) => (
                            <div className="my-2 overflow-x-auto">
                              <table className="w-full border-collapse border border-border text-xs">
                                {children}
                              </table>
                            </div>
                          ),
                          th: ({ children }) => (
                            <th className="border border-border bg-muted/60 px-2.5 py-1.5 text-left font-semibold">
                              {children}
                            </th>
                          ),
                          td: ({ children }) => (
                            <td className="border border-border px-2.5 py-1.5">{children}</td>
                          ),
                        }}
                      >
                        {result.markdown || ""}
                      </ReactMarkdown>
                    </div>
                  </CardContent>
                </Card>
              )}
            </div>
          </div>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
