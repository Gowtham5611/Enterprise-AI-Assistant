"use client";

import * as React from "react";
import { Github, Globe, Linkedin, Mail } from "lucide-react";
import { siteConfig, type ConnectLink } from "@/config/site";
import { API_BASE_URL } from "@/lib/api";
import { cn } from "@/lib/utils";

type ReadyState = "loading" | "operational" | "degraded";

function ConnectIcon({ id }: { id: ConnectLink["id"] }) {
  switch (id) {
    case "github":
      return <Github className="h-4 w-4" aria-hidden="true" />;
    case "linkedin":
      return <Linkedin className="h-4 w-4" aria-hidden="true" />;
    case "portfolio":
      return <Globe className="h-4 w-4" aria-hidden="true" />;
    case "email":
      return <Mail className="h-4 w-4" aria-hidden="true" />;
  }
}

export function Footer({
  variant = "compact",
  className,
}: {
  variant?: "compact" | "full";
  className?: string;
}) {
  const [status, setStatus] = React.useState<ReadyState>("loading");

  React.useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const origin = API_BASE_URL.replace(/\/api\/v1$/, "");
    fetch(`${origin}/api/ready`, { signal: controller.signal })
      .then(async (res) => {
        if (!active) return;
        if (!res.ok) {
          setStatus("degraded");
          return;
        }
        const data = (await res.json()) as { ready?: boolean; status?: string };
        const isReady =
          data.ready === true || data.status === "ready" || data.status === "ok";
        setStatus(isReady ? "operational" : "degraded");
      })
      .catch(() => {
        if (active) setStatus("degraded");
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  const statusPill = (
    <span
      role="status"
      aria-live="polite"
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium",
        status === "operational"
          ? "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800/60 dark:bg-emerald-950/60 dark:text-emerald-200"
          : status === "degraded"
          ? "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/60 dark:bg-amber-950/60 dark:text-amber-200"
          : "border-border bg-muted text-muted-foreground"
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          "h-1.5 w-1.5 rounded-full",
          status === "operational"
            ? "bg-emerald-600 dark:bg-emerald-400"
            : status === "degraded"
            ? "bg-amber-600 dark:bg-amber-400"
            : "bg-slate-400 animate-pulse"
        )}
      />
      <span>
        {status === "operational"
          ? "All systems operational"
          : status === "degraded"
          ? "Degraded"
          : "Checking status"}
      </span>
    </span>
  );

  if (variant === "full") {
    return (
      <footer
        aria-label="Site footer"
        className={cn(
          "border-t border-border/80 bg-card/70 px-5 py-6 text-xs text-muted-foreground sm:px-8",
          className
        )}
      >
        <div className="mx-auto flex max-w-4xl flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-foreground">
                Built by {siteConfig.author}
              </span>
              <span aria-hidden="true">·</span>
              <a
                href={siteConfig.repoUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="font-medium text-primary hover:underline"
              >
                Project Repository
              </a>
              <span className="rounded-md border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[11px] text-foreground">
                {siteConfig.version}
              </span>
            </div>
            <div>{statusPill}</div>
          </div>

          <div className="flex flex-col gap-2 sm:items-end">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              Connect
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {siteConfig.connectLinks.map((item) => (
                <a
                  key={item.id}
                  href={item.href}
                  aria-label={item.ariaLabel}
                  {...(item.external
                    ? { target: "_blank", rel: "noopener noreferrer" }
                    : {})}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:bg-accent"
                >
                  <ConnectIcon id={item.id} />
                  <span>{item.label}</span>
                </a>
              ))}
            </div>
          </div>
        </div>
      </footer>
    );
  }

  return (
    <footer
      aria-label="Workspace footer"
      className={cn(
        "border-t border-border/80 bg-card/60 px-4 py-3 text-xs text-muted-foreground sm:px-6 lg:px-8",
        className
      )}
    >
      <div className="mx-auto flex max-w-7xl flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <span>
            Built by <strong className="font-medium text-foreground">{siteConfig.author}</strong>
          </span>
          <span aria-hidden="true">·</span>
          <a
            href={siteConfig.repoUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium text-primary hover:underline"
          >
            Repository
          </a>
          <span className="rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-foreground">
            {siteConfig.version}
          </span>
          {statusPill}
        </div>

        <div className="flex items-center gap-1.5">
          <span className="mr-1 text-[11px] font-medium text-muted-foreground">Connect:</span>
          {siteConfig.connectLinks.map((item) => (
            <a
              key={item.id}
              href={item.href}
              aria-label={item.ariaLabel}
              title={item.label}
              {...(item.external
                ? { target: "_blank", rel: "noopener noreferrer" }
                : {})}
              className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-transparent text-muted-foreground transition-colors hover:border-border hover:bg-accent hover:text-foreground"
            >
              <ConnectIcon id={item.id} />
            </a>
          ))}
        </div>
      </div>
    </footer>
  );
}
