import * as React from "react";
import { cn } from "@/lib/utils";

export function Avatar({
  name,
  className,
  size = "md",
}: {
  name?: string | null;
  className?: string;
  size?: "sm" | "md" | "lg";
}) {
  const initials = (name || "EA")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("");

  const sizes = {
    sm: "h-7 w-7 text-[11px]",
    md: "h-8 w-8 text-xs",
    lg: "h-10 w-10 text-sm",
  };

  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-full bg-primary/15 font-semibold text-primary ring-1 ring-primary/20",
        sizes[size],
        className
      )}
    >
      {initials || "EA"}
    </span>
  );
}
