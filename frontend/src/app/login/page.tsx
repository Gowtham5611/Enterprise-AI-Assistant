"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Eye, EyeOff, Lock, Mail, ShieldCheck, User as UserIcon } from "lucide-react";
import { toast } from "sonner";
import { ApiClientError, authApi } from "@/lib/api";
import { siteConfig } from "@/config/site";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/store/auth";
import { AuthSplitLayout } from "@/components/auth-split-layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

const SUPPORT_EMAIL = siteConfig.contactEmail;

type LoginPortal = "user" | "admin";

export default function LoginPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const setAuth = useAuthStore((s) => s.setAuth);
  const [portal, setPortal] = React.useState<LoginPortal>("user");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [sessionNotice, setSessionNotice] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [registrationEnabled, setRegistrationEnabled] = React.useState<boolean | null>(null);
  const [pendingNotice, setPendingNotice] = React.useState<string | null>(null);

  React.useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      const reason = params.get("reason");
      if (reason === "expired") {
        setSessionNotice("Session expired, please sign in again.");
      } else if (reason === "background") {
        setSessionNotice("Session ended, please sign in again.");
      }
      if (reason === "pending") {
        setPendingNotice("Request submitted. Your account is awaiting administrator approval.");
      }
      if (params.get("portal") === "admin" || (params.get("next") || "").startsWith("/admin")) {
        setPortal("admin");
      }
    }
    let active = true;
    authApi
      .config()
      .then((cfg) => {
        if (!active) return;
        const mode = cfg.registration_mode ?? (cfg.registration_enabled ? "open" : "invite");
        setRegistrationEnabled(mode !== "invite");
      })
      .catch(() => {
        if (active) setRegistrationEnabled(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handlePortalSwitch = (nextPortal: LoginPortal) => {
    setPortal(nextPortal);
    setErrorMsg(null);
    setPendingNotice(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setPendingNotice(null);
    setLoading(true);
    try {
      const res = await authApi.login(email, password, portal);
      if (portal === "admin" && res.user.role !== "admin") {
        setErrorMsg("Invalid credentials or insufficient access");
        toast.error("Invalid credentials or insufficient access");
        return;
      }
      queryClient.clear();
      setAuth(res.user, res.tokens);
      toast.success(`Welcome back, ${res.user.name}`);
      const params =
        typeof window !== "undefined"
          ? new URLSearchParams(window.location.search)
          : null;
      const next = params?.get("next");
      const safeNext =
        next && next.startsWith("/") && !next.startsWith("//") ? next : null;
      if (portal === "admin") {
        router.push(safeNext && safeNext.startsWith("/admin") ? safeNext : "/admin");
      } else {
        router.push(safeNext || "/dashboard");
      }
    } catch (err) {
      if (portal === "user" && err instanceof ApiClientError && err.code === "ACCOUNT_PENDING") {
        setPendingNotice(err.message);
        toast.info(err.message);
      } else {
        const msg =
          portal === "admin"
            ? err instanceof ApiClientError && err.status === 429
              ? err.message
              : "Invalid credentials or insufficient access"
            : err instanceof ApiClientError
            ? err.message
            : "Invalid email or password";
        setErrorMsg(msg);
        toast.error(msg);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthSplitLayout>
      <Card className="border-border/80 shadow-md">
        <CardHeader className="space-y-3">
          <div
            role="tablist"
            aria-label="Sign-in mode"
            className="grid grid-cols-2 rounded-xl border border-border bg-surface-subtle p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={portal === "user"}
              onClick={() => handlePortalSwitch("user")}
              className={cn(
                "inline-flex min-h-[40px] items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
                portal === "user"
                  ? "bg-card text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <UserIcon className="h-3.5 w-3.5" aria-hidden="true" />
              User
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={portal === "admin"}
              onClick={() => handlePortalSwitch("admin")}
              className={cn(
                "inline-flex min-h-[40px] items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
                portal === "admin"
                  ? "bg-card text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Administrator
            </button>
          </div>

          <div className="space-y-1">
            <h1 className="text-2xl font-bold tracking-tight text-foreground">
              {portal === "admin" ? "Administrator Sign in" : "Sign in to Enterprise AI"}
            </h1>
            <CardDescription>
              {portal === "admin"
                ? "Sign in with an administrator account to open workspace governance and approvals."
                : "Enter your credentials to access your organization's knowledge workspace."}
            </CardDescription>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {sessionNotice && (
            <div
              role="status"
              className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2.5 text-xs font-medium text-amber-950 dark:border-amber-800 dark:bg-amber-950/60 dark:text-amber-100"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{sessionNotice}</span>
            </div>
          )}

          {pendingNotice && (
            <div
              role="status"
              className="flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/10 px-3 py-2.5 text-xs font-medium text-foreground"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
              <span>{pendingNotice}</span>
            </div>
          )}

          {errorMsg && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2.5 text-xs font-medium text-destructive"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <label htmlFor="email" className="block text-sm font-medium text-foreground">
                Work Email
              </label>
              <div className="relative">
                <Mail
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  id="email"
                  type="email"
                  inputMode="email"
                  autoComplete="off"
                  placeholder="Enter your work email"
                  className="h-11 pl-9"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="password" className="block text-sm font-medium text-foreground">
                Password
              </label>
              <div className="relative">
                <Lock
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  className="h-11 pl-9 pr-11"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide secret input" : "Show secret input"}
                  className="absolute right-1.5 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground hover:text-foreground"
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <Button type="submit" className="h-11 w-full" loading={loading}>
              {loading
                ? "Signing in..."
                : portal === "admin"
                ? "Sign in as Administrator"
                : "Sign in"}
            </Button>
          </form>

          {registrationEnabled === true ? (
            <div className="border-t border-border/70 pt-4 text-center text-sm text-muted-foreground">
              Don&apos;t have an account?{" "}
              <Link href="/register" className="font-medium text-primary hover:underline">
                Create account
              </Link>
            </div>
          ) : registrationEnabled === false ? (
            <div className="rounded-lg border border-border/80 bg-surface-subtle px-3.5 py-3 text-center text-xs text-muted-foreground leading-relaxed">
              Access is by invitation. Contact your administrator —{" "}
              <a
                href={`mailto:${SUPPORT_EMAIL}?subject=Enterprise%20AI%20Access%20Request`}
                className="font-medium text-primary hover:underline"
              >
                Request access
              </a>
              .
            </div>
          ) : null}
        </CardContent>
      </Card>
    </AuthSplitLayout>
  );
}
