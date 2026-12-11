import * as React from "react";
import { cn } from "@/lib/utils";

export function BrandMark({ className }: { className?: string }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      fill="none"
      className={cn("h-8 w-8 shrink-0", className)}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="eaLogoGrad" x1="6" y1="6" x2="58" y2="58" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#2563eb" />
          <stop offset="100%" stopColor="#4f46e5" />
        </linearGradient>
      </defs>
      <rect x="4" y="4" width="56" height="56" rx="14" fill="url(#eaLogoGrad)" />
      <path
        d="M21 22.5C21 20.567 22.567 19 24.5 19H35.5C37.433 19 39 20.567 39 22.5V26H25.5C23.015 26 21 28.015 21 30.5V22.5Z"
        fill="#ffffff"
        fillOpacity="0.95"
      />
      <rect x="21" y="29" width="22" height="6" rx="3" fill="#ffffff" />
      <path
        d="M21 38C21 38 21 41.5 24.5 41.5H39.5C41.433 41.5 43 39.933 43 38V37.5H24.5C22.567 37.5 21 38 21 38Z"
        fill="#93c5fd"
      />
      <circle cx="43.5" cy="21.5" r="4" fill="#38bdf8" />
    </svg>
  );
}

export function BrandLogo({
  compact = false,
  className,
  inverted = false,
}: {
  compact?: boolean;
  className?: string;
  inverted?: boolean;
}) {
  return (
    <div className={cn("inline-flex items-center gap-2.5", className)}>
      <BrandMark className="h-8 w-8" />
      {!compact && (
        <div className="flex flex-col leading-none">
          <span
            className={cn(
              "text-sm font-semibold tracking-tight",
              inverted ? "text-white" : "text-foreground"
            )}
          >
            Enterprise AI
          </span>
          <span
            className={cn(
              "mt-0.5 text-[11px] font-medium",
              inverted ? "text-slate-300" : "text-muted-foreground"
            )}
          >
            Knowledge &amp; Research
          </span>
        </div>
      )}
    </div>
  );
}
