"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Bot, Clock, FileText, FlaskConical, MessageSquare } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";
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

export default function DashboardPage() {
  const user = useAuthStore((s) => s.user);
  const overviewQuery = useQuery({
    queryKey: ["dashboard-overview"],
    queryFn: () => apiFetch<OverviewData>("/admin/overview"),
  });

  const data = overviewQuery.data;

  return (
    <AuthGuard>
      <AppShell>
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">
              Welcome, {user?.name}
            </h1>
            <p className="text-sm text-muted-foreground">
              Department: {user?.department} · Role: {user?.role}
            </p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-sm font-medium">Total Documents</CardTitle>
                <FileText className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{data?.total_documents ?? 0}</div>
                <p className="text-xs text-muted-foreground">
                  {data?.indexed_documents ?? 0} indexed
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-sm font-medium">Questions Asked</CardTitle>
                <MessageSquare className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">{data?.total_questions ?? 0}</div>
                <p className="text-xs text-muted-foreground">With document citations</p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between pb-2">
                <CardTitle className="text-sm font-medium">Processing Queue</CardTitle>
                <Clock className="h-4 w-4 text-primary" />
              </CardHeader>
              <CardContent>
                <div className="text-2xl font-bold">
                  {data?.processing_queue.length ?? 0}
                </div>
                <p className="text-xs text-muted-foreground">Documents in pipeline</p>
              </CardContent>
            </Card>

            <Link href="/research">
              <Card className="h-full transition-colors hover:border-primary/50">
                <CardHeader className="flex flex-row items-center justify-between pb-2">
                  <CardTitle className="text-sm font-medium">Multi-Agent Research</CardTitle>
                  <FlaskConical className="h-4 w-4 text-primary" />
                </CardHeader>
                <CardContent>
                  <CardDescription>
                    Compare documents &amp; export DOCX/PDF reports
                  </CardDescription>
                </CardContent>
              </Card>
            </Link>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Recent Activity</CardTitle>
              </CardHeader>
              <CardContent>
                {(data?.recent_activity ?? []).length === 0 ? (
                  <p className="text-sm text-muted-foreground">No recent queries yet.</p>
                ) : (
                  <div className="space-y-2">
                    {data?.recent_activity.map((item) => (
                      <div
                        key={item.id}
                        className="flex items-center justify-between rounded border p-2.5 text-xs"
                      >
                        <span className="truncate pr-3 font-medium">{item.query}</span>
                        <div className="flex items-center gap-2 shrink-0">
                          {item.cache_hit && <Badge variant="success">cached</Badge>}
                          <Badge variant="outline">{item.latency_ms} ms</Badge>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle className="text-base">Accessible Documents</CardTitle>
                <Link href="/documents" className="text-xs text-primary hover:underline">
                  Manage all
                </Link>
              </CardHeader>
              <CardContent>
                {(data?.top_documents ?? []).length === 0 ? (
                  <p className="text-sm text-muted-foreground">No documents uploaded yet.</p>
                ) : (
                  <div className="space-y-2">
                    {data?.top_documents.map((doc) => (
                      <div
                        key={doc.id}
                        className="flex items-center justify-between rounded border p-2.5 text-xs"
                      >
                        <div className="flex items-center gap-2 truncate">
                          <Bot className="h-3.5 w-3.5 text-primary shrink-0" />
                          <span className="truncate font-medium">{doc.filename}</span>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          <Badge variant="secondary">{doc.department}</Badge>
                          <Badge variant={doc.status === "indexed" ? "success" : "warning"}>
                            {doc.status}
                          </Badge>
                        </div>
                      </div>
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
