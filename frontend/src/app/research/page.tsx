"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CheckCircle2,
  Clock,
  Download,
  FileText,
  FlaskConical,
  Play,
  Search,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import type { DocumentItem } from "@/components/documents/documents-table";
import { MarkdownContent } from "@/components/markdown-content";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { Textarea } from "@/components/ui/textarea";
import { API_BASE_URL, apiFetch, jobsApi } from "@/lib/api";
import { useAuthStore } from "@/store/auth";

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
  const [docSearch, setDocSearch] = React.useState("");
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

  const filteredDocs = React.useMemo(() => {
    const q = docSearch.trim().toLowerCase();
    const list = docsQuery.data?.items ?? [];
    return q ? list.filter((d) => d.filename.toLowerCase().includes(q)) : list;
  }, [docsQuery.data, docSearch]);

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
          <PageHeader
            breadcrumbs={[{ label: "Workspace", href: "/dashboard" }, { label: "Research" }]}
            title="Research Assistant"
            description="Compare documents, compute verified metrics, and generate exportable executive reports."
          />

          <div className="grid gap-6 lg:grid-cols-3">
            {/* Configuration */}
            <Card className="lg:col-span-1 h-fit">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <FlaskConical className="h-4 w-4 text-primary" aria-hidden="true" />
                  Task Setup
                </CardTitle>
                <CardDescription>Select documents and synthesis workflow</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <Select
                  id="research-action"
                  label="Research Action"
                  value={action}
                  onChange={(e) =>
                    setAction(e.target.value as "report" | "compare" | "summarize")
                  }
                >
                  <option value="report">Generate Report</option>
                  <option value="compare">Compare Documents</option>
                  <option value="summarize">Summarize &amp; Key Info</option>
                </Select>

                <Textarea
                  id="research-prompt"
                  label="Research Prompt"
                  rows={3}
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  placeholder="Describe the analysis or comparison you need..."
                />

                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium text-foreground">
                      Documents ({selectedIds.length} selected)
                    </span>
                    {selectedIds.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setSelectedIds([])}
                        className="text-xs font-medium text-primary hover:underline"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                  <div className="relative">
                    <Search
                      className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground"
                      aria-hidden="true"
                    />
                    <Input
                      aria-label="Filter documents for research"
                      placeholder="Filter indexed files..."
                      className="h-8 pl-8 text-xs"
                      value={docSearch}
                      onChange={(e) => setDocSearch(e.target.value)}
                    />
                  </div>
                  <div className="max-h-52 space-y-1 overflow-y-auto rounded-lg border border-border bg-surface-subtle/40 p-2">
                    {docsQuery.isLoading ? (
                      <Skeleton className="h-24 w-full" />
                    ) : filteredDocs.length === 0 ? (
                      <p className="py-4 text-center text-xs text-muted-foreground">
                        No indexed documents found.
                      </p>
                    ) : (
                      filteredDocs.map((doc) => (
                        <label
                          key={doc.id}
                          className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs transition-colors hover:bg-accent"
                        >
                          <input
                            type="checkbox"
                            checked={selectedIds.includes(doc.id)}
                            onChange={() => toggleDoc(doc.id)}
                            className="h-3.5 w-3.5 rounded border-input accent-primary"
                          />
                          <span className="truncate flex-1">{doc.filename}</span>
                        </label>
                      ))
                    )}
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    Leave empty to search across all documents you can access.
                  </p>
                </div>

                <Button
                  type="button"
                  className="w-full"
                  loading={running}
                  onClick={runResearch}
                  disabled={running || !topic.trim()}
                >
                  {!running && <Play className="h-4 w-4" aria-hidden="true" />}
                  {running ? "Running Multi-Agent Graph..." : "Run Research"}
                </Button>
              </CardContent>
            </Card>

            {/* Stepper Timeline & Report Output */}
            <div className="space-y-6 lg:col-span-2 min-w-0">
              <Card>
                <CardHeader className="flex flex-row items-center justify-between gap-2">
                  <div>
                    <CardTitle>Agent Execution Timeline</CardTitle>
                    <CardDescription>
                      Live supervisor orchestration across specialized agents
                    </CardDescription>
                  </div>
                  {running && <StatusChip status="running" label="Executing" />}
                </CardHeader>
                <CardContent>
                  {steps.length === 0 ? (
                    <EmptyState
                      icon={FlaskConical}
                      title={
                        running
                          ? "Supervisor initializing agents..."
                          : "Ready for multi-agent research"
                      }
                      description="Configure a prompt and click Run Research to watch each agent step execute."
                    />
                  ) : (
                    <ol className="relative space-y-3 border-l-2 border-border pl-5 ml-2">
                      {steps.map((s, idx) => (
                        <li
                          key={`${s.agent}-${idx}`}
                          className="relative rounded-xl border border-border/80 bg-surface-subtle/40 p-3.5 text-xs"
                        >
                          <span
                            aria-hidden="true"
                            className="absolute -left-[29px] top-3.5 flex h-5 w-5 items-center justify-center rounded-full bg-card ring-2 ring-border"
                          >
                            {s.status === "completed" ? (
                              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                            ) : (
                              <Clock className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400 animate-pulse" />
                            )}
                          </span>
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="font-semibold capitalize text-foreground">{s.agent}</p>
                            <Badge variant="outline" className="font-mono text-[11px]">
                              {s.duration_ms ?? 0} ms
                            </Badge>
                          </div>
                          {s.output_summary && (
                            <p className="mt-1.5 text-muted-foreground leading-relaxed">
                              {s.output_summary}
                            </p>
                          )}
                        </li>
                      ))}
                    </ol>
                  )}
                </CardContent>
              </Card>

              {result && (
                <Card>
                  <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-3">
                    <div>
                      <CardTitle>{result.title || "Final Report"}</CardTitle>
                      {action === "compare" && (
                        <CardDescription>
                          Structured side-by-side document comparison
                        </CardDescription>
                      )}
                    </div>
                    {runId && (
                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => downloadReport("docx")}
                        >
                          <Download className="h-3.5 w-3.5" aria-hidden="true" />
                          DOCX
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => downloadReport("pdf")}
                        >
                          <Download className="h-3.5 w-3.5" aria-hidden="true" />
                          PDF
                        </Button>
                        <Button
                          type="button"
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
                          <Download className="h-3.5 w-3.5" aria-hidden="true" />
                          Markdown
                        </Button>
                      </div>
                    )}
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <MarkdownContent content={result.markdown || ""} />
                    {result.citations && result.citations.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 border-t border-border pt-3">
                        {result.citations.map((c, idx) => (
                          <Badge key={`${c.filename}-${c.page}-${idx}`} variant="outline">
                            <FileText className="h-3 w-3 text-primary" aria-hidden="true" />
                            {c.filename}, p.{c.page}
                          </Badge>
                        ))}
                      </div>
                    )}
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
