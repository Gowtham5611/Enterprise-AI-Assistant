import * as React from "react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";

const IN_PROGRESS = new Set([
  "queued",
  "pending_upload",
  "processing",
  "parsing",
  "chunking",
  "embedding",
  "running",
  "waiting",
]);

export function StatusChip({
  status,
  label,
  className,
}: {
  status: string;
  label?: string;
  className?: string;
}) {
  const norm = status.toLowerCase();
  const isOk = ["indexed", "completed", "ready", "operational", "active", "ok"].includes(norm);
  const isErr = ["failed", "error", "revoked", "inactive", "down"].includes(norm);
  const isBusy = IN_PROGRESS.has(norm);

  const variant = isOk ? "success" : isErr ? "destructive" : isBusy ? "warning" : "secondary";
  const dotColor = isOk
    ? "bg-emerald-600 dark:bg-emerald-400"
    : isErr
    ? "bg-red-600 dark:bg-red-400"
    : isBusy
    ? "bg-amber-600 dark:bg-amber-400 animate-pulse"
    : "bg-slate-400";

  return (
    <Badge variant={variant} className={cn("whitespace-nowrap font-medium", className)}>
      <span className={cn("h-1.5 w-1.5 rounded-full shrink-0", dotColor)} aria-hidden="true" />
      <span>{label ?? status}</span>
    </Badge>
  );
}
