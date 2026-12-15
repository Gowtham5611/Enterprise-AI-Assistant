"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LogOut, Monitor, Moon, ShieldCheck, Sun } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { Progress } from "@/components/ui/progress";
import { StatusChip } from "@/components/ui/status-chip";
import { ApiClientError, authApi } from "@/lib/api";
import { useAuthStore } from "@/store/auth";
import { useThemeStore } from "@/store/theme";

const IDLE_MINUTES = Number(process.env.NEXT_PUBLIC_IDLE_TIMEOUT_MINUTES || "30");

export default function SettingsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, setUser, refreshToken, logout } = useAuthStore();
  const { mode, setMode } = useThemeStore();
  const [name, setName] = React.useState(user?.name ?? "");
  const [department, setDepartment] = React.useState(user?.department ?? "");
  const [saving, setSaving] = React.useState(false);
  const quotasQuery = useQuery({
    queryKey: ["my-quotas"],
    queryFn: () => authApi.quotas(),
    retry: false,
  });

  React.useEffect(() => {
    if (user) {
      setName(user.name);
      setDepartment(user.department);
    }
  }, [user]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const updated = await authApi.updateMe({
        name,
        department,
        preferences: { theme: mode },
      });
      setUser(updated);
      toast.success("Profile updated");
    } catch (err) {
      toast.error(err instanceof ApiClientError ? err.message : "Update failed");
    } finally {
      setSaving(false);
    }
  };

  const handleSignOut = async () => {
    try {
      await authApi.logout(refreshToken);
    } catch {
      // ignore logout error
    } finally {
      logout();
      queryClient.clear();
      toast.success("Signed out");
      router.push("/login");
    }
  };

  return (
    <AuthGuard>
      <AppShell>
        <div className="mx-auto max-w-3xl space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Workspace", href: "/dashboard" }, { label: "Settings" }]}
            title="Settings"
            description="Manage your profile, visual theme preference, and active session security."
          />

          <Card>
            <CardHeader>
              <CardTitle>Profile</CardTitle>
              <CardDescription>
                Signed in as {user?.email} ({user?.role})
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleSave} className="space-y-4">
                <Input
                  id="settings-name"
                  label="Full Name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
                <Input
                  id="settings-department"
                  label="Department"
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                  required
                />
                <Button type="submit" loading={saving}>
                  {saving ? "Saving..." : "Save changes"}
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Appearance</CardTitle>
              <CardDescription>
                Theme preference is saved locally per browser without storing account credentials.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant={mode === "system" ? "default" : "outline"}
                onClick={() => setMode("system")}
              >
                <Monitor className="h-3.5 w-3.5" aria-hidden="true" />
                System
              </Button>
              <Button
                type="button"
                size="sm"
                variant={mode === "light" ? "default" : "outline"}
                onClick={() => setMode("light")}
              >
                <Sun className="h-3.5 w-3.5" aria-hidden="true" />
                Light
              </Button>
              <Button
                type="button"
                size="sm"
                variant={mode === "dark" ? "default" : "outline"}
                onClick={() => setMode("dark")}
              >
                <Moon className="h-3.5 w-3.5" aria-hidden="true" />
                Dark
              </Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Usage &amp; Quotas</CardTitle>
              <CardDescription>
                Personal limits protect shared provider capacity across workspace teams.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {quotasQuery.data ? (
                [
                  {
                    label: "Documents",
                    used: quotasQuery.data.usage.documents_used,
                    max: quotasQuery.data.limits.max_documents,
                    unit: "files",
                  },
                  {
                    label: "Storage",
                    used: quotasQuery.data.usage.storage_mb_used,
                    max: quotasQuery.data.limits.max_storage_mb,
                    unit: "MB",
                  },
                  {
                    label: "Chat messages today",
                    used: quotasQuery.data.usage.chat_messages_today,
                    max: quotasQuery.data.limits.daily_chat_messages,
                    unit: "/day",
                  },
                  {
                    label: "Image analyses today",
                    used: quotasQuery.data.usage.image_analyses_today,
                    max: quotasQuery.data.limits.daily_image_analyses,
                    unit: "/day",
                  },
                  {
                    label: "Research jobs today",
                    used: quotasQuery.data.usage.research_jobs_today,
                    max: quotasQuery.data.limits.daily_research_jobs,
                    unit: "/day",
                  },
                ].map((m) => (
                  <div key={m.label} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-foreground">{m.label}</span>
                      <span className="tabular-nums text-muted-foreground">
                        {m.used} / {m.max} {m.unit}
                      </span>
                    </div>
                    <Progress value={Math.min(100, Math.round((m.used / Math.max(1, m.max)) * 100))} />
                  </div>
                ))
              ) : (
                <p className="text-xs text-muted-foreground">Loading usage meters...</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between gap-2">
              <div>
                <CardTitle className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-primary" aria-hidden="true" />
                  Current Session
                </CardTitle>
                <CardDescription>
                  Tokens are scoped to this browser tab session and clear automatically on close or{" "}
                  {IDLE_MINUTES} minutes of inactivity.
                </CardDescription>
              </div>
              <StatusChip status="active" label="Active session" />
            </CardHeader>
            <CardContent className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-muted-foreground">
                Role: <strong className="text-foreground capitalize">{user?.role}</strong> ·
                Department: <strong className="text-foreground">{user?.department}</strong>
              </p>
              <Button type="button" variant="destructive" size="sm" onClick={handleSignOut}>
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                Sign out
              </Button>
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
