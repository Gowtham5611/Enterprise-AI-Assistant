"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Clock, Eye, EyeOff } from "lucide-react";
import { toast } from "sonner";
import { ApiClientError, authApi } from "@/lib/api";
import { siteConfig } from "@/config/site";
import { useAuthStore } from "@/store/auth";
import type { RegistrationMode } from "@/types/api";
import { AuthSplitLayout } from "@/components/auth-split-layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const SUPPORT_EMAIL = siteConfig.contactEmail;

function evaluatePasswordStrength(password: string) {
  const checks = [
    { label: "At least 10 characters", met: password.length >= 10 },
    { label: "One uppercase letter (A-Z)", met: /[A-Z]/.test(password) },
    { label: "One lowercase letter (a-z)", met: /[a-z]/.test(password) },
    { label: "One number (0-9)", met: /\d/.test(password) },
  ];
  const score = checks.filter((c) => c.met).length;
  return { checks, score, valid: score === checks.length };
}

export default function RegisterPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const setAuth = useAuthStore((s) => s.setAuth);
  const [name, setName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [department, setDepartment] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [confirmPassword, setConfirmPassword] = React.useState("");
  const [termsAccepted, setTermsAccepted] = React.useState(false);
  const [website, setWebsite] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [pendingMessage, setPendingMessage] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [registrationMode, setRegistrationMode] = React.useState<RegistrationMode | null>(null);

  const strength = React.useMemo(() => evaluatePasswordStrength(password), [password]);

  React.useEffect(() => {
    let active = true;
    authApi
      .config()
      .then((cfg) => {
        if (!active) return;
        const resolved =
          cfg.registration_mode ?? (cfg.registration_enabled ? "open" : "invite");
        setRegistrationMode(resolved);
      })
      .catch(() => {
        if (active) setRegistrationMode("invite");
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!strength.valid) {
      setErrorMsg("Password must satisfy all security requirements below.");
      return;
    }
    if (password !== confirmPassword) {
      setErrorMsg("Password confirmation does not match.");
      return;
    }
    if (!termsAccepted) {
      setErrorMsg("Please review and accept the Terms and Privacy Policy.");
      return;
    }
    setLoading(true);
    try {
      const res = await authApi.register({
        name,
        email,
        department,
        password,
        terms_accepted: termsAccepted,
        website,
      });
      if ("tokens" in res) {
        queryClient.clear();
        setAuth(res.user, res.tokens);
        toast.success("Account created successfully");
        router.push("/dashboard");
      } else {
        setPendingMessage(
          res.message || "Request submitted, an administrator will review it."
        );
        toast.success("Access request submitted for administrator review");
      }
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Registration failed";
      setErrorMsg(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthSplitLayout>
      <Card className="border-border/80 shadow-md">
        <CardHeader className="space-y-1.5">
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            {pendingMessage ? "Request Submitted" : "Request Workspace Access"}
          </h1>
          <CardDescription>
            {pendingMessage
              ? "Your workspace registration request is queued for review."
              : "Create an account to request access to your department's knowledge base."}
          </CardDescription>
        </CardHeader>

        <CardContent>
          {registrationMode === "invite" ? (
            <div className="space-y-4 text-center text-sm text-muted-foreground">
              <p className="rounded-lg border border-border bg-surface-subtle p-4 text-xs leading-relaxed">
                Access is by invitation. Public self-registration is disabled in this environment.
                Contact your administrator —{" "}
                <a
                  href={`mailto:${SUPPORT_EMAIL}?subject=Enterprise%20AI%20Access%20Request`}
                  className="font-medium text-primary hover:underline"
                >
                  Request access
                </a>
                .
              </p>
              <Link
                href="/login"
                className="inline-block text-sm font-medium text-primary hover:underline"
              >
                Back to Sign in
              </Link>
            </div>
          ) : pendingMessage ? (
            <div className="space-y-4 text-sm">
              <div className="flex items-start gap-3 rounded-xl border border-primary/30 bg-primary/5 p-4">
                <Clock className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
                <div className="space-y-1">
                  <p className="font-semibold text-foreground">
                    Request submitted, an administrator will review it
                  </p>
                  <p className="text-xs leading-relaxed text-muted-foreground">
                    Once an administrator approves your request and confirms your department
                    permissions, you can sign in using your email and password.
                  </p>
                </div>
              </div>
              <Link
                href="/login?reason=pending"
                className="inline-flex w-full items-center justify-center rounded-lg border border-border px-4 py-2 text-sm font-medium text-foreground hover:bg-accent"
              >
                Return to Sign in
              </Link>
            </div>
          ) : (
            <>
              {errorMsg && (
                <div
                  role="alert"
                  className="mb-4 flex items-start gap-2 rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2.5 text-xs font-medium text-destructive"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{errorMsg}</span>
                </div>
              )}

              <form onSubmit={handleSubmit} className="space-y-4">
                {/* Hidden honeypot input for automated bot traps */}
                <div className="sr-only" aria-hidden="true">
                  <label htmlFor="website">Organization Website</label>
                  <input
                    id="website"
                    name="website"
                    type="text"
                    tabIndex={-1}
                    autoComplete="off"
                    value={website}
                    onChange={(e) => setWebsite(e.target.value)}
                  />
                </div>

                <Input
                  id="name"
                  label="Full Name"
                  placeholder="Enter your full name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
                <Input
                  id="email"
                  label="Work Email"
                  type="email"
                  autoComplete="off"
                  placeholder="Enter your work email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
                <Input
                  id="department"
                  label="Department"
                  placeholder="e.g. Engineering, Finance, HR"
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                  required
                />
                <div className="space-y-1.5">
                  <label htmlFor="password" className="block text-sm font-medium text-foreground">
                    Password
                  </label>
                  <div className="relative">
                    <Input
                      id="password"
                      type={showPassword ? "text" : "password"}
                      autoComplete="new-password"
                      minLength={10}
                      placeholder="Minimum 10 characters"
                      className="pr-10"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={showPassword ? "Hide secret input" : "Show secret input"}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground hover:text-foreground"
                    >
                      {showPassword ? (
                        <EyeOff className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <Eye className="h-4 w-4" aria-hidden="true" />
                      )}
                    </button>
                  </div>

                  {/* Strength meter */}
                  <div className="space-y-1.5 pt-1">
                    <div className="grid grid-cols-4 gap-1" aria-hidden="true">
                      {[1, 2, 3, 4].map((step) => (
                        <div
                          key={step}
                          className={cn(
                            "h-1.5 rounded-full transition-colors",
                            strength.score >= step
                              ? strength.score <= 2
                                ? "bg-amber-500"
                                : strength.score === 3
                                ? "bg-primary"
                                : "bg-emerald-500"
                              : "bg-muted"
                          )}
                        />
                      ))}
                    </div>
                    <ul className="grid grid-cols-2 gap-x-2 gap-y-1 text-[11px]">
                      {strength.checks.map((c) => (
                        <li
                          key={c.label}
                          className={cn(
                            "flex items-center gap-1",
                            c.met ? "text-emerald-700 dark:text-emerald-300" : "text-muted-foreground"
                          )}
                        >
                          <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" />
                          <span>{c.label}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                <Input
                  id="confirm-password"
                  label="Confirm Password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  placeholder="Re-enter your password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  error={
                    confirmPassword && confirmPassword !== password
                      ? "Passwords do not match"
                      : undefined
                  }
                  required
                />

                <label className="flex items-start gap-2.5 text-xs text-muted-foreground">
                  <input
                    id="terms-checkbox"
                    type="checkbox"
                    checked={termsAccepted}
                    onChange={(e) => setTermsAccepted(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-border accent-primary"
                    required
                  />
                  <span>
                    I accept the{" "}
                    <Link href="/terms" className="font-medium text-primary hover:underline">
                      Terms of Service
                    </Link>{" "}
                    and{" "}
                    <Link href="/privacy" className="font-medium text-primary hover:underline">
                      Privacy Notice
                    </Link>{" "}
                    covering workspace storage and AI provider processing.
                  </span>
                </label>

                <Button
                  type="submit"
                  className="w-full"
                  loading={loading}
                  disabled={registrationMode === null}
                >
                  {loading
                    ? "Submitting..."
                    : registrationMode === "approval"
                    ? "Submit access request"
                    : "Create account"}
                </Button>
              </form>

              <div className="mt-4 border-t border-border/70 pt-4 text-center text-sm text-muted-foreground">
                Already have an account?{" "}
                <Link href="/login" className="font-medium text-primary hover:underline">
                  Sign in
                </Link>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </AuthSplitLayout>
  );
}
