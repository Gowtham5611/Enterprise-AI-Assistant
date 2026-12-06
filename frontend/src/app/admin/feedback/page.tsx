"use client";

import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Feedback Review</h1>
            <p className="text-sm text-muted-foreground">
              User ratings exported into future retrieval fine-tuning sets
            </p>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Submitted Feedback</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {(fbQuery.data ?? []).length === 0 ? (
                <p className="text-sm text-muted-foreground">No feedback submitted yet.</p>
              ) : (
                fbQuery.data?.map((f) => (
                  <div key={f.id} className="rounded border p-3 text-xs space-y-1">
                    <div className="flex items-center justify-between">
                      <Badge variant={f.rating === "up" ? "success" : "destructive"}>
                        {f.rating === "up" ? "Thumbs Up" : "Thumbs Down"}
                      </Badge>
                      <span className="text-muted-foreground">
                        {new Date(f.created_at).toLocaleString()}
                      </span>
                    </div>
                    {f.comment && <p className="font-medium">Comment: {f.comment}</p>}
                    <p className="text-muted-foreground">{f.message_preview}</p>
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
