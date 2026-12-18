"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bot,
  ChevronLeft,
  ChevronRight,
  FileText,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  MoreHorizontal,
  Search,
  Server,
  Settings,
  Shield,
  ThumbsUp,
  Users,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { apiFetch, authApi } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/store/auth";
import { Avatar } from "@/components/ui/avatar";
import { BrandLogo } from "@/components/ui/brand-logo";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuItem, DropdownMenuSeparator } from "@/components/ui/dropdown-menu";
import { CommandPalette } from "@/components/command-palette";
import { ErrorBoundary } from "@/components/error-boundary";
import { Footer } from "@/components/footer";
import { OllamaStatusBanner } from "@/components/ollama-banner";
import { ThemeToggle } from "@/components/theme-toggle";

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
  { label: "Usage & Metrics", href: "/admin/usage", icon: BarChart3, adminOnly: true },
  { label: "Errors", href: "/admin/errors", icon: AlertTriangle, adminOnly: true },
  { label: "Feedback", href: "/admin/feedback", icon: ThumbsUp, adminOnly: true },
  { label: "Evaluation", href: "/admin/evaluation", icon: Activity, adminOnly: true },
  { label: "Knowledge Graph", href: "/admin/graph", icon: Server, adminOnly: true },
  { label: "MCP Servers", href: "/admin/mcp", icon: Server, adminOnly: true },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, refreshToken, logout } = useAuthStore();
  const [mobileOpen, setMobileOpen] = React.useState(false);
  const [collapsed, setCollapsed] = React.useState(false);
  const [paletteOpen, setPaletteOpen] = React.useState(false);

  const isAdmin = user?.role === "admin";
  const pendingQuery = useQuery({
    queryKey: ["admin-pending-count"],
    enabled: Boolean(isAdmin),
    queryFn: () => apiFetch<{ pending_users_count?: number }>("/admin/overview"),
    staleTime: 30_000,
    retry: false,
  });
  const pendingCount = pendingQuery.data?.pending_users_count ?? 0;

  const visibleItems = NAV_ITEMS.filter((item) => !item.adminOnly || isAdmin);
  const mainItems = visibleItems.filter((i) => !i.adminOnly);
  const adminItems = visibleItems.filter((i) => i.adminOnly);

  React.useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleLogout = React.useCallback(async () => {
    try {
      await authApi.logout(refreshToken);
    } catch {
      // ignore logout API failure
    } finally {
      logout({ broadcast: true, reason: "manual" });
      queryClient.clear();
      toast.success("Signed out");
      router.push("/login");
    }
  }, [logout, queryClient, refreshToken, router]);

  const currentTitle =
    NAV_ITEMS.find((item) => pathname === item.href || pathname.startsWith(`${item.href}/`))
      ?.label ?? "Workspace";

  const renderLinks = (isCollapsed: boolean, navIdPrefix: string) => (
    <div className="flex flex-col gap-5 px-2.5 py-4">
      <nav aria-label={`${navIdPrefix} workspace`} className="space-y-1">
        {!isCollapsed && (
          <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Workspace
          </p>
        )}
        {mainItems.map((item) => {
          const Icon = item.icon;
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              onClick={() => setMobileOpen(false)}
              title={isCollapsed ? item.label : undefined}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                isCollapsed && "justify-center px-2",
                active
                  ? "bg-primary/10 text-primary shadow-[inset_0_0_0_1px_hsl(var(--primary)/0.18)]"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground"
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              {!isCollapsed && <span className="truncate">{item.label}</span>}
            </Link>
          );
        })}
      </nav>

      {adminItems.length > 0 && (
        <nav aria-label={`${navIdPrefix} administration`} className="space-y-1">
          {!isCollapsed && (
            <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              Administration
            </p>
          )}
          {adminItems.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                title={isCollapsed ? item.label : undefined}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                  isCollapsed && "justify-center px-2",
                  active
                    ? "bg-primary/10 text-primary shadow-[inset_0_0_0_1px_hsl(var(--primary)/0.18)]"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                {!isCollapsed && (
                  <span className="flex flex-1 items-center justify-between gap-2 truncate">
                    <span className="truncate">{item.label}</span>
                    {item.href === "/admin/users" && pendingCount > 0 && (
                      <span
                        aria-label={`${pendingCount} pending requests`}
                        className="rounded-full bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-300"
                      >
                        {pendingCount}
                      </span>
                    )}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      )}
    </div>
  );

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-primary focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-primary-foreground"
      >
        Skip to main content
      </a>

      {/* Desktop Sidebar */}
      <aside
        aria-label="Primary sidebar"
        className={cn(
          "hidden shrink-0 border-r border-border/80 bg-card transition-all duration-200 md:flex md:flex-col",
          collapsed ? "w-[72px]" : "w-64"
        )}
      >
        <div
          className={cn(
            "flex h-14 items-center border-b border-border/80 px-3",
            collapsed ? "justify-center" : "justify-between px-4"
          )}
        >
          <Link
            href="/dashboard"
            aria-label={collapsed ? "Enterprise AI Dashboard" : undefined}
            className="min-w-0"
          >
            <BrandLogo compact={collapsed} />
          </Link>
          {!collapsed && (
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              onClick={() => setCollapsed(true)}
              aria-label="Collapse sidebar"
              title="Collapse sidebar"
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
          )}
        </div>
        <div className="flex-1 overflow-y-auto">{renderLinks(collapsed, "Sidebar")}</div>
        {collapsed && (
          <div className="border-t border-border/80 p-2 flex justify-center">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              onClick={() => setCollapsed(false)}
              aria-label="Expand sidebar"
              title="Expand sidebar"
            >
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        )}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div
            className="fixed inset-0 bg-slate-950/55 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside
            aria-label="Mobile navigation drawer"
            className="relative z-10 flex w-72 flex-col border-r border-border bg-card shadow-2xl"
          >
            <div className="flex h-14 items-center justify-between border-b border-border px-4">
              <BrandLogo />
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
            <div className="flex-1 overflow-y-auto">{renderLinks(false, "Mobile")}</div>
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-border/80 bg-card/90 px-4 backdrop-blur-md sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              className="md:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </Button>
            <span className="truncate text-sm font-medium text-muted-foreground">
              {currentTitle}
            </span>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setPaletteOpen(true)}
              title="Open command palette (Ctrl+K)"
              className="hidden sm:inline-flex h-8 gap-2 px-2.5 text-xs text-muted-foreground font-normal"
            >
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Quick jump...</span>
              <kbd className="rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] text-foreground">
                Ctrl K
              </kbd>
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              onClick={() => setPaletteOpen(true)}
              aria-label="Search commands"
              className="sm:hidden"
            >
              <Search className="h-4 w-4" />
            </Button>

            <ThemeToggle compact />

            <DropdownMenu
              trigger={
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-9 gap-2 px-2"
                >
                  <Avatar name={user?.name} size="sm" />
                  <span className="hidden max-w-[130px] truncate text-xs font-medium sm:inline">
                    {user?.name || "Account"}
                  </span>
                  <span className="sr-only">account menu</span>
                </Button>
              }
            >
              <div className="px-3 py-2">
                <p className="truncate text-xs font-semibold text-foreground">{user?.name}</p>
                <p className="truncate text-[11px] text-muted-foreground">
                  {user?.role} · {user?.department}
                </p>
              </div>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={() => router.push("/settings")}>
                <Settings className="h-3.5 w-3.5" aria-hidden="true" />
                Settings
              </DropdownMenuItem>
              <DropdownMenuItem onClick={handleLogout} destructive>
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                Sign out
              </DropdownMenuItem>
            </DropdownMenu>
          </div>
        </header>

        <OllamaStatusBanner />

        <main id="main-content" className="flex-1 px-4 py-6 pb-24 sm:px-6 md:pb-6 lg:px-8">
          <div className="mx-auto w-full max-w-7xl">
            <ErrorBoundary>{children}</ErrorBoundary>
          </div>
        </main>

        <Footer variant="compact" />
      </div>

      {/* Fixed Mobile Bottom Tab Bar */}
      <nav
        aria-label="Mobile quick navigation"
        data-testid="mobile-bottom-nav"
        className="fixed inset-x-0 bottom-0 z-40 flex items-center justify-around border-t border-border/80 bg-card/95 px-1 pt-1 pb-[max(0.25rem,env(safe-area-inset-bottom))] backdrop-blur-md md:hidden"
      >
        {[
          { label: "Chat", href: "/chat", icon: MessageSquare },
          { label: "Docs", href: "/documents", icon: FileText },
          { label: "Research", href: "/research", icon: FlaskConical },
          { label: "Home", href: "/dashboard", icon: LayoutDashboard },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = pathname === tab.href || pathname.startsWith(`${tab.href}/`);
          return (
            <Link
              key={tab.href}
              href={tab.href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex min-h-[44px] min-w-[44px] flex-1 flex-col items-center justify-center gap-0.5 rounded-lg px-2 py-1 text-[10px] font-medium transition-colors duration-150",
                active
                  ? "text-primary"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Icon className="h-4 w-4" aria-hidden="true" />
              <span>{tab.label}</span>
            </Link>
          );
        })}
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          aria-label="More navigation routes"
          className="flex min-h-[44px] min-w-[44px] flex-1 flex-col items-center justify-center gap-0.5 rounded-lg px-2 py-1 text-[10px] font-medium text-muted-foreground transition-colors duration-150 hover:text-foreground"
        >
          <MoreHorizontal className="h-4 w-4" aria-hidden="true" />
          <span>More</span>
        </button>
      </nav>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        isAdmin={Boolean(isAdmin)}
        onSignOut={handleLogout}
      />
    </div>
  );
}
