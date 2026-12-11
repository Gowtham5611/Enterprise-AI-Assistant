import Link from "next/link";
import { ArrowLeft, SearchX } from "lucide-react";
import { Footer } from "@/components/footer";
import { BrandLogo } from "@/components/ui/brand-logo";
import { Button } from "@/components/ui/button";

export default function NotFoundPage() {
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="border-b border-border/70 bg-card/80 px-6 py-4">
        <div className="mx-auto flex max-w-6xl items-center justify-between">
          <Link href="/dashboard" aria-label="Enterprise AI home">
            <BrandLogo />
          </Link>
        </div>
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-16">
        <div className="w-full max-w-md rounded-2xl border border-border bg-card p-8 text-center shadow-sm">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <SearchX className="h-6 w-6" aria-hidden="true" />
          </div>
          <p className="font-mono text-xs font-semibold uppercase tracking-widest text-primary">
            404 · Not Found
          </p>
          <h1 className="mt-2 text-2xl font-bold tracking-tight">
            This page could not be found
          </h1>
          <p className="mt-2 text-sm text-muted-foreground leading-relaxed">
            The route may have moved, or you do not have an active workspace link here.
          </p>
          <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
            <Link href="/dashboard">
              <Button type="button" size="default">
                <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                Back to Workspace
              </Button>
            </Link>
            <Link href="/login">
              <Button type="button" variant="outline" size="default">
                Sign in
              </Button>
            </Link>
          </div>
        </div>
      </main>

      <Footer variant="compact" />
    </div>
  );
}
