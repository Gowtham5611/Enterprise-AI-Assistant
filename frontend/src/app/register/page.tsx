"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Eye, EyeOff } from "lucide-react";
import { toast } from "sonner";
import { ApiClientError, authApi } from "@/lib/api";
import { useAuthStore } from "@/store/auth";
import { AuthSplitLayout } from "@/components/auth-split-layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

const SUPPORT_EMAIL =
  process.env.NEXT_PUBLIC_CONTACT_EMAIL || "gowthammysonrgr@gmail.com";

export default function RegisterPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const setAuth = useAuthStore((s) => s.setAuth);
  const [name, setName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [department, setDepartment] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [showPassword, setShowPassword] = React.useState(false);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(false);
  const [registrationEnabled, setRegistrationEnabled] = React.useState<boolean | null>(null);

  React.useEffect(() => {
    let active = true;
    authApi
      .config()
      .then((cfg) => {
        if (active) setRegistrationEnabled(Boolean(cfg.registration_enabled));
      })
      .catch(() => {
        if (active) setRegistrationEnabled(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await authApi.register({ name, email, department, password });
      queryClient.clear();
      setAuth(res.user, res.tokens);
      toast.success("Account created successfully");
      router.push("/dashboard");
    } catch (err) {
      const msg =
        err instanceof ApiClientError ? err.message : "Registration failed";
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
            Create an Account
          </h1>
          <CardDescription>
            Register to access your department&apos;s documents and research tools.
          </CardDescription>
        </CardHeader>

        <CardContent>
          {registrationEnabled === false ? (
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
                      minLength={8}
                      placeholder="Minimum 8 characters"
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
                </div>
                <Button
                  type="submit"
                  className="w-full"
                  loading={loading}
                  disabled={registrationEnabled === null}
                >
                  {loading ? "Creating account..." : "Create account"}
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
