"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Bot, Calculator, FileSearch, FileText, Search } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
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

  return (
    <AuthGuard>
      <AppShell>
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Multi-Agent System</h1>
            <p className="text-sm text-muted-foreground">
              LangGraph supervisor orchestrating specialized enterprise agents
            </p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {AGENTS.map((a) => {
              const Icon = a.icon;
              return (
                <Card key={a.name}>
                  <CardHeader className="pb-2">
                    <div className="flex items-center gap-2">
                      <Icon className="h-4 w-4 text-primary" />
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
              <CardTitle className="flex items-center gap-2 text-base">
                <Bot className="h-4 w-4 text-primary" />
                Run History
              </CardTitle>
            </CardHeader>
            <CardContent>
              {(runsQuery.data ?? []).length === 0 ? (
                <p className="text-sm text-muted-foreground">No agent runs yet.</p>
              ) : (
                <div className="divide-y">
                  {(runsQuery.data ?? []).map((r) => (
                    <Link
                      key={r.id}
                      href={`/agents/${r.id}`}
                      className="flex items-center justify-between py-3 text-sm hover:bg-muted/30 px-2 rounded"
                    >
                      <div className="min-w-0 pr-4">
                        <p className="truncate font-medium">{r.task}</p>
                        <p className="text-xs text-muted-foreground">
                          {r.agent_type} · {new Date(r.created_at).toLocaleString()}
                        </p>
                      </div>
                      <Badge variant={r.status === "completed" ? "success" : "secondary"}>
                        {r.status}
                      </Badge>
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
