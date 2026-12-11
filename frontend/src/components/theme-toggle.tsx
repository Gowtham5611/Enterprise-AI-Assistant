"use client";

import * as React from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuItem } from "@/components/ui/dropdown-menu";
import { useThemeStore, type ThemeMode } from "@/store/theme";

export function useResolvedDark(): boolean {
  const mode = useThemeStore((s) => s.mode);
  const [sysDark, setSysDark] = React.useState(false);

  React.useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    setSysDark(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setSysDark(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  return mode === "dark" || (mode === "system" && sysDark);
}

export function ThemeToggle({ compact = true }: { compact?: boolean }) {
  const { mode, setMode, toggle } = useThemeStore();
  const isDark = useResolvedDark();

  if (compact) {
    return (
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        onClick={() => toggle(isDark)}
        aria-label={isDark ? "Switch to light theme" : "Switch to dark theme"}
        title={isDark ? "Switch to light theme" : "Switch to dark theme"}
      >
        {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </Button>
    );
  }

  const labels: Record<ThemeMode, string> = {
    system: "System",
    light: "Light",
    dark: "Dark",
  };

  return (
    <DropdownMenu
      trigger={
        <Button
          type="button"
          variant="outline"
          size="sm"
          aria-label="Theme preference"
          className="gap-1.5"
        >
          {isDark ? <Moon className="h-3.5 w-3.5" /> : <Sun className="h-3.5 w-3.5" />}
          <span>{labels[mode]}</span>
        </Button>
      }
    >
      <DropdownMenuItem onClick={() => setMode("system")}>
        <Monitor className="h-3.5 w-3.5" />
        System default
      </DropdownMenuItem>
      <DropdownMenuItem onClick={() => setMode("light")}>
        <Sun className="h-3.5 w-3.5" />
        Light
      </DropdownMenuItem>
      <DropdownMenuItem onClick={() => setMode("dark")}>
        <Moon className="h-3.5 w-3.5" />
        Dark
      </DropdownMenuItem>
    </DropdownMenu>
  );
}
