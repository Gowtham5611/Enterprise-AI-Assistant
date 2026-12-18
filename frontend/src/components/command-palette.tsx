"use client";

import * as React from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  FileText,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  Moon,
  QrCode,
  Search,
  Server,
  Settings,
  Shield,
  Sun,
  ThumbsUp,
  Users,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useThemeStore } from "@/store/theme";
import { useResolvedDark } from "@/components/theme-toggle";

interface CommandAction {
  id: string;
  label: string;
  category: string;
  keywords: string;
  icon: React.ComponentType<{ className?: string }>;
  onSelect: () => void;
}

export function CommandPalette({
  open,
  onClose,
  isAdmin,
  onSignOut,
}: {
  open: boolean;
  onClose: () => void;
  isAdmin: boolean;
  onSignOut: () => void;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const isDark = useResolvedDark();
  const toggleTheme = useThemeStore((s) => s.toggle);
  const [query, setQuery] = React.useState("");
  const [activeIndex, setActiveIndex] = React.useState(0);
  const inputRef = React.useRef<HTMLInputElement>(null);

  const actions = React.useMemo<CommandAction[]>(() => {
    const go = (href: string) => {
      onClose();
      router.push(href);
    };

    const base: CommandAction[] = [
      { id: "dash", label: "Go to Dashboard", category: "Navigate", keywords: "overview kpi home", icon: LayoutDashboard, onSelect: () => go("/dashboard") },
      { id: "chat", label: "Open RAG Chat", category: "Navigate", keywords: "ask questions citations", icon: MessageSquare, onSelect: () => go("/chat") },
      { id: "docs", label: "Browse Documents", category: "Navigate", keywords: "upload pdf index files", icon: FileText, onSelect: () => go("/documents") },
      { id: "research", label: "Start Multi-Agent Research", category: "Navigate", keywords: "compare report summary", icon: FlaskConical, onSelect: () => go("/research") },
      { id: "agents", label: "View Agent Runs", category: "Navigate", keywords: "langgraph trace timeline", icon: Bot, onSelect: () => go("/agents") },
      { id: "settings", label: "Profile & Session Settings", category: "Navigate", keywords: "preferences profile", icon: Settings, onSelect: () => go("/settings") },
      {
        id: "theme",
        label: isDark ? "Switch to Light Theme" : "Switch to Dark Theme",
        category: "Actions",
        keywords: "appearance color dark light mode",
        icon: isDark ? Sun : Moon,
        onSelect: () => {
          toggleTheme(isDark);
          onClose();
        },
      },
      {
        id: "signout",
        label: "Sign out",
        category: "Account",
        keywords: "logout exit session",
        icon: LogOut,
        onSelect: () => {
          onClose();
          onSignOut();
        },
      },
    ];

    if (pathname?.startsWith("/chat") || pathname?.startsWith("/documents")) {
      base.splice(6, 0, {
        id: "scan-qr",
        label: "Scan QR Code",
        category: "Actions",
        keywords: "qr camera barcode scan",
        icon: QrCode,
        onSelect: () => {
          onClose();
          window.dispatchEvent(new CustomEvent("open-qr-scanner"));
        },
      });
    }

    if (isAdmin) {
      base.splice(
        6,
        0,
        { id: "users", label: "Admin: User Management", category: "Admin", keywords: "accounts roles invite", icon: Users, onSelect: () => go("/admin/users") },
        { id: "perms", label: "Admin: Permissions", category: "Admin", keywords: "rbac access visibility", icon: Shield, onSelect: () => go("/admin/permissions") },
        { id: "usage", label: "Admin: Usage & Metrics", category: "Admin", keywords: "tokens latency cache analytics", icon: BarChart3, onSelect: () => go("/admin/usage") },
        { id: "errors", label: "Admin: Error Logs", category: "Admin", keywords: "audit failures", icon: AlertTriangle, onSelect: () => go("/admin/errors") },
        { id: "feedback", label: "Admin: Feedback Review", category: "Admin", keywords: "thumbs down rating", icon: ThumbsUp, onSelect: () => go("/admin/feedback") },
        { id: "eval", label: "Admin: Evaluation & Models", category: "Admin", keywords: "ragas recall benchmarks", icon: Activity, onSelect: () => go("/admin/evaluation") },
        { id: "graph", label: "Admin: Knowledge Graph", category: "Admin", keywords: "entities relations", icon: Server, onSelect: () => go("/admin/graph") },
        { id: "mcp", label: "Admin: MCP Servers", category: "Admin", keywords: "tools protocol", icon: Server, onSelect: () => go("/admin/mcp") }
      );
    }

    return base;
  }, [isAdmin, isDark, onClose, onSignOut, pathname, router, toggleTheme]);

  const filtered = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return actions;
    return actions.filter(
      (a) =>
        a.label.toLowerCase().includes(q) ||
        a.category.toLowerCase().includes(q) ||
        a.keywords.toLowerCase().includes(q)
    );
  }, [actions, query]);

  React.useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
      setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  React.useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((prev) => (filtered.length ? (prev + 1) % filtered.length : 0));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((prev) =>
        filtered.length ? (prev - 1 + filtered.length) % filtered.length : 0
      );
    } else if (e.key === "Enter" && filtered[activeIndex]) {
      e.preventDefault();
      filtered[activeIndex].onSelect();
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4">
      <div
        className="fixed inset-0 bg-slate-950/55 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onKeyDown={handleKeyDown}
        className="relative z-10 w-full max-w-lg overflow-hidden rounded-2xl border border-border bg-card shadow-2xl"
      >
        <div className="flex items-center gap-2.5 border-b border-border px-4 py-3">
          <Search className="h-4 w-4 text-muted-foreground shrink-0" aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to page or run an action..."
            aria-label="Search pages and actions"
            className="w-full bg-transparent text-sm text-foreground placeholder:text-muted-foreground focus:outline-none"
          />
          <kbd className="hidden rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground sm:inline-block">
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-2" role="listbox" aria-label="Commands">
          {filtered.length === 0 ? (
            <p className="py-8 text-center text-xs text-muted-foreground">
              No matching pages or actions.
            </p>
          ) : (
            filtered.map((item, idx) => {
              const Icon = item.icon;
              const selected = idx === activeIndex;
              return (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={item.onSelect}
                  className={cn(
                    "flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-left text-sm transition-colors",
                    selected
                      ? "bg-primary/10 text-primary"
                      : "text-foreground hover:bg-muted"
                  )}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span className="font-medium">{item.label}</span>
                  </span>
                  <span className="text-[11px] font-medium text-muted-foreground">
                    {item.category}
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
