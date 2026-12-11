"use client";

import { useQuery } from "@tanstack/react-query";
import { ThumbsUp } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { TableSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { apiFetch } from "@/lib/api";

interface FeedbackItem {
  id: string;
  rating: "up" | "down";
  comment: string | null;
  message_preview: string;
  created_at: string;
}

export default function AdminFeedbackPage() {
  const fbQuery = useQuery({
    queryKey: ["admin-feedback"],
    queryFn: () => apiFetch<FeedbackItem[]>("/admin/feedback"),
  });

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "Feedback" }]}
            title="Feedback Review"
            description="User ratings captured from cited chat sessions for future retrieval tuning."
          />

          <Card>
            <CardHeader>
              <CardTitle>Submitted Feedback</CardTitle>
              <CardDescription>{(fbQuery.data ?? []).length} submission(s)</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {fbQuery.isLoading ? (
                <TableSkeleton rows={4} cols={3} />
              ) : (fbQuery.data ?? []).length === 0 ? (
                <EmptyState
                  icon={ThumbsUp}
                  title="No feedback submitted yet"
                  description="Thumbs up/down ratings submitted on chat answers appear here."
                />
              ) : (
                fbQuery.data?.map((f) => (
                  <div key={f.id} className="rounded-xl border border-border/80 bg-surface-subtle/40 p-4 text-xs space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <StatusChip
                        status={f.rating === "up" ? "ok" : "failed"}
                        label={f.rating === "up" ? "Helpful" : "Needs improvement"}
                      />
                      <span className="font-mono text-muted-foreground">
                        {new Date(f.created_at).toLocaleString()}
                      </span>
                    </div>
                    {f.comment && <p className="font-medium text-foreground">Comment: {f.comment}</p>}
                    <p className="text-muted-foreground leading-relaxed">{f.message_preview}</p>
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
