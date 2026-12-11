"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bot, Calculator, FileSearch, FileText, Search } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { TableSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { apiFetch } from "@/lib/api";

interface AgentRunItem {
  id: string;
  agent_type: string;
  task: string;
  status: string;
  created_at: string;
}

const AGENTS = [
  {
    name: "Research Agent",
    icon: Search,
    desc: "Performs multi-query hybrid retrieval across permitted documents.",
  },
  {
    name: "Document Analysis Agent",
    icon: FileSearch,
    desc: "Extracts facts, tables, figures, and cross-document comparisons.",
  },
  {
    name: "Data Analysis Agent",
    icon: Calculator,
    desc: "Executes AST-validated Python/pandas calculations in a restricted sandbox.",
  },
  {
    name: "Report Agent",
    icon: FileText,
    desc: "Synthesizes executive Markdown reports exportable to DOCX and PDF.",
  },
];

export default function AgentsPage() {
  const runsQuery = useQuery({
    queryKey: ["agent-runs"],
    queryFn: () => apiFetch<AgentRunItem[]>("/agents/runs"),
  });

  const runs = runsQuery.data ?? [];

  return (
    <AuthGuard>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Workspace", href: "/dashboard" }, { label: "Agents" }]}
            title="Multi-Agent System"
            description="LangGraph supervisor orchestrating specialized enterprise synthesis and calculation agents."
          />

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {AGENTS.map((a) => {
              const Icon = a.icon;
              return (
                <Card key={a.name}>
                  <CardHeader className="pb-2">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
                        <Icon className="h-4 w-4" aria-hidden="true" />
                      </div>
                      <CardTitle className="text-sm">{a.name}</CardTitle>
                    </div>
                  </CardHeader>
                  <CardContent>
                    <CardDescription className="text-xs">{a.desc}</CardDescription>
                  </CardContent>
                </Card>
              );
            })}
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Bot className="h-4 w-4 text-primary" aria-hidden="true" />
                Run History
              </CardTitle>
              <CardDescription>
                Inspect full LangGraph execution traces and generated deliverables
              </CardDescription>
            </CardHeader>
            <CardContent>
              {runsQuery.isLoading ? (
                <TableSkeleton rows={4} cols={3} />
              ) : runs.length === 0 ? (
                <EmptyState
                  icon={Bot}
                  title="No agent runs recorded yet"
                  description="Launch a workflow from the Research page to create a multi-agent execution trace."
                />
              ) : (
                <div className="divide-y divide-border/70 rounded-lg border border-border/70">
                  {runs.map((r) => (
                    <Link
                      key={r.id}
                      href={`/agents/${r.id}`}
                      className="flex items-center justify-between gap-4 px-4 py-3.5 text-sm transition-colors hover:bg-muted/40"
                    >
                      <div className="min-w-0">
                        <p className="truncate font-medium text-foreground">{r.task}</p>
                        <p className="mt-0.5 text-xs text-muted-foreground">
                          <span className="capitalize">{r.agent_type}</span> ·{" "}
                          {new Date(r.created_at).toLocaleString()}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        <StatusChip status={r.status} />
                        <ArrowRight className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
                      </div>
                    </Link>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
