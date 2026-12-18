"use client";

import * as React from "react";
import { BookOpenCheck, FileCheck2, FlaskConical, ShieldCheck } from "lucide-react";
import { BrandLogo } from "@/components/ui/brand-logo";
import { Footer } from "@/components/footer";
import { ThemeToggle } from "@/components/theme-toggle";

const HIGHLIGHTS = [
  {
    icon: ShieldCheck,
    title: "Permission-aware answers",
    desc: "Every dense and BM25 query is filtered by user role and department before retrieval.",
  },
  {
    icon: BookOpenCheck,
    title: "Page-level citations",
    desc: "Verify claims in one click inside the source drawer with exact highlighted excerpts.",
  },
  {
    icon: FlaskConical,
    title: "Multi-agent research",
    desc: "LangGraph agents compare files, compute verified metrics, and export PDF/DOCX reports.",
  },
];

export function AuthSplitLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col lg:flex-row bg-background text-foreground">
      {/* Left Enterprise Showcase */}
      <aside
        aria-label="Product overview"
        className="relative hidden lg:flex lg:w-[50%] xl:w-[52%] flex-col justify-between overflow-hidden bg-slate-950 p-10 xl:p-14 text-slate-100"
      >
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_20%_15%,rgba(37,99,235,0.22),transparent_45%),radial-gradient(circle_at_85%_80%,rgba(79,70,229,0.18),transparent_45%)]"
        />
        <div className="relative z-10 flex items-center justify-between">
          <BrandLogo inverted />
          <span className="rounded-full border border-slate-700/80 bg-slate-900/80 px-3 py-1 text-[11px] font-medium text-slate-300">
            Enterprise Knowledge Platform
          </span>
        </div>

        <div className="relative z-10 my-auto space-y-8 py-8">
          <div className="space-y-3">
            <p className="text-xs font-semibold uppercase tracking-widest text-blue-400">
              Grounded Enterprise RAG
            </p>
            <h2 className="text-3xl xl:text-4xl font-bold tracking-tight text-white leading-[1.15]">
              Ask your company&apos;s documents. Get cited answers.
            </h2>
            <p className="max-w-lg text-sm text-slate-300 leading-relaxed">
              Private document indexing, hybrid vector + keyword retrieval, and auditable
              AI synthesis built for regulated enterprise teams.
            </p>
          </div>

          <ul className="space-y-4">
            {HIGHLIGHTS.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.title} className="flex items-start gap-3.5">
                  <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-blue-500/30 bg-blue-500/15 text-blue-300">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <div>
                    <p className="text-sm font-semibold text-white">{item.title}</p>
                    <p className="text-xs text-slate-300 leading-relaxed">{item.desc}</p>
                  </div>
                </li>
              );
            })}
          </ul>

          {/* Product Preview Card */}
          <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-5 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div className="flex items-center gap-2 text-xs font-medium text-slate-200">
                <FileCheck2 className="h-4 w-4 text-blue-400" aria-hidden="true" />
                <span>Cited Workspace Preview</span>
              </div>
              <span className="rounded-full bg-emerald-950/80 border border-emerald-700/60 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                Verified · RBAC Filtered
              </span>
            </div>
            <div className="mt-3 space-y-2.5 text-xs">
              <div className="ml-auto max-w-[80%] rounded-xl bg-blue-600 px-3 py-2 text-white">
                Summarize annual revenue growth and policy compliance milestones.
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-slate-200 space-y-2">
                <p className="leading-relaxed text-slate-200">
                  Revenue increased across core business lines in Q4, while quarterly compliance
                  audits achieved 100% completion across all tracked policy controls.
                </p>
                <div className="flex flex-wrap gap-1.5">
                  <span className="inline-flex items-center rounded-md border border-slate-700 bg-slate-800/90 px-2 py-0.5 font-mono text-[10px] text-blue-300">
                    Annual_Report.pdf, p.1
                  </span>
                  <span className="inline-flex items-center rounded-md border border-slate-700 bg-slate-800/90 px-2 py-0.5 font-mono text-[10px] text-blue-300">
                    Company_Rules.pdf, p.2
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>

        <p className="relative z-10 text-xs text-slate-400">
          Zero cross-session auto-login · Strict document isolation
        </p>
      </aside>

      {/* Right Auth Column */}
      <div className="flex flex-1 flex-col min-w-0">
        <header className="flex items-center justify-between px-4 pt-[max(1rem,env(safe-area-inset-top))] pb-3 sm:px-8">
          <div className="lg:hidden min-w-0">
            <BrandLogo />
            <p className="mt-1 text-xs font-medium text-muted-foreground">
              Ask your company&apos;s documents. Get cited answers.
            </p>
          </div>
          <div className="ml-auto flex shrink-0 items-center gap-2">
            <ThemeToggle compact />
          </div>
        </header>

        <main
          id="main-content"
          className="flex flex-1 items-center justify-center px-4 py-6 sm:px-8"
        >
          <div className="w-full max-w-md">{children}</div>
        </main>

        <Footer variant="full" className="pb-[max(1.25rem,env(safe-area-inset-bottom))]" />
      </div>
    </div>
  );
}
