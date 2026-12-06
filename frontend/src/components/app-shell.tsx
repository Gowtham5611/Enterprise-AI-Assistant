"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Bot,
  FileText,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Server,
  Settings,
  Shield,
  Sun,
  ThumbsUp,
  Users,
  AlertTriangle,
  BarChart3,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { authApi } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/store/auth";
import { Button } from "@/components/ui/button";
import { OllamaStatusBanner } from "@/components/ollama-banner";

interface NavItem {
  label: string;
  href: string;
  icon: React.ComponentType<{ className?: string }>;
  adminOnly?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { label: "Chat", href: "/chat", icon: MessageSquare },
  { label: "Documents", href: "/documents", icon: FileText },
  { label: "Research", href: "/research", icon: FlaskConical },
  { label: "Agents", href: "/agents", icon: Bot },
  { label: "Settings", href: "/settings", icon: Settings },
  { label: "Users", href: "/admin/users", icon: Users, adminOnly: true },
  { label: "Permissions", href: "/admin/permissions", icon: Shield, adminOnly: true },
  { label: "Usage & Cost", href: "/admin/usage", icon: BarChart3, adminOnly: true },
  { label: "Errors", href: "/admin/errors", icon: AlertTriangle, adminOnly: true },
  { label: "Feedback", href: "/admin/feedback", icon: ThumbsUp, adminOnly: true },
  { label: "Evaluation", href: "/admin/evaluation", icon: Activity, adminOnly: true },
  { label: "Knowledge Graph", href: "/admin/graph", icon: Server, adminOnly: true },
  { label: "MCP Servers", href: "/admin/mcp", icon: Server, adminOnly: true },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, refreshToken, theme, setTheme, logout } = useAuthStore();
  const [mobileOpen, setMobileOpen] = React.useState(false);

  const isAdmin = user?.role === "admin";
  const visibleItems = NAV_ITEMS.filter((item) => !item.adminOnly || isAdmin);
  const mainItems = visibleItems.filter((i) => !i.adminOnly);
  const adminItems = visibleItems.filter((i) => i.adminOnly);

  const handleLogout = async () => {
    try {
      await authApi.logout(refreshToken);
    } catch {
      // ignore logout API failure
    } finally {
      logout();
      toast.success("Logged out");
      router.push("/login");
    }
  };

  const renderLinks = () => (
    <div className="flex flex-col gap-6 px-3 py-4">
      <div className="space-y-1">
        <p className="px-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
          Workspace
        </p>
        {mainItems.map((item) => {
          const Icon = item.icon;
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setMobileOpen(false)}
              className={cn(
                "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                active
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground"
              )}
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </div>

      {adminItems.length > 0 && (
        <div className="space-y-1">
          <p className="px-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Administration
          </p>
          {adminItems.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                className={cn(
                  "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                  active
                    ? "bg-primary/10 text-primary"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );

  return (
    <div className="flex min-h-screen bg-background">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r bg-card md:flex md:flex-col">
        <div className="flex h-14 items-center border-b px-4">
          <Link href="/dashboard" className="flex items-center gap-2 font-semibold">
            <Bot className="h-5 w-5 text-primary" />
            <span className="truncate text-sm">Enterprise AI</span>
          </Link>
        </div>
        <div className="flex-1 overflow-y-auto">{renderLinks()}</div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-black/50"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 flex w-64 flex-col border-r bg-card">
            <div className="flex h-14 items-center justify-between border-b px-4">
              <span className="font-semibold text-sm">Enterprise AI</span>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Close navigation"
                onClick={() => setMobileOpen(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
            <div className="flex-1 overflow-y-auto">{renderLinks()}</div>
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b bg-card px-4">
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="icon"
              className="md:hidden"
              aria-label="Open navigation"
              onClick={() => setMobileOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </Button>
            <span className="text-sm font-medium text-muted-foreground">
              Knowledge &amp; Research Assistant
            </span>
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="icon"
              aria-label="Toggle theme"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? (
                <Sun className="h-4 w-4" />
              ) : (
                <Moon className="h-4 w-4" />
              )}
            </Button>
            {user && (
              <div className="hidden items-center gap-2 text-xs sm:flex">
                <span className="font-medium">{user.name}</span>
                <span className="rounded bg-secondary px-2 py-0.5 capitalize text-secondary-foreground">
                  {user.role} · {user.department}
                </span>
              </div>
            )}
            <Button
              variant="ghost"
              size="icon"
              aria-label="Log out"
              onClick={handleLogout}
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        </header>

        <OllamaStatusBanner />
        <main className="flex-1 p-4 md:p-6">{children}</main>
      </div>
    </div>
  );
}
