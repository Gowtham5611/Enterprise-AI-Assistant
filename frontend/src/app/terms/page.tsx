import Link from "next/link";
import { AuthSplitLayout } from "@/components/auth-split-layout";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";

export default function TermsPage() {
  return (
    <AuthSplitLayout>
      <Card className="border-border/80 shadow-md">
        <CardHeader className="space-y-1.5">
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Terms of Service
          </h1>
          <CardDescription>
            Standard template terms for Enterprise AI Knowledge &amp; Research Assistant. Have your
            organization&apos;s legal team review before production rollout.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-xs leading-relaxed text-muted-foreground">
          <section className="space-y-1">
            <h2 className="text-sm font-semibold text-foreground">1. Authorized Workspace Access</h2>
            <p>
              Accounts are provisioned or approved by an organization administrator. Credentials are
              personal and must not be shared across individuals or automated scripts without explicit
              administrator approval.
            </p>
          </section>
          <section className="space-y-1">
            <h2 className="text-sm font-semibold text-foreground">2. Uploaded Files &amp; AI Processing</h2>
            <p>
              Documents, spreadsheets, images, and scanned pages uploaded to the workspace are parsed,
              indexed into permission-scoped vector collections, and processed by the configured AI
              provider (embeddings, vision analysis, and language generation) strictly to fulfill
              authorized search, chat, and research requests.
            </p>
          </section>
          <section className="space-y-1">
            <h2 className="text-sm font-semibold text-foreground">3. Acceptable Use &amp; Quotas</h2>
            <p>
              Usage limits apply per user across document storage, daily messages, image analysis, and
              research jobs so shared provider rate limits remain reliable for every team member.
            </p>
          </section>
          <section className="space-y-1">
            <h2 className="text-sm font-semibold text-foreground">4. Verification Advisory</h2>
            <p>
              AI-generated answers, extracted tables, and decoded QR payloads are derived from user
              uploads and untrusted sources; verify critical outputs against the linked source page
              before making operational decisions.
            </p>
          </section>
          <div className="flex gap-4 border-t border-border/70 pt-4 text-xs font-medium">
            <Link href="/privacy" className="text-primary hover:underline">
              Privacy Notice
            </Link>
            <Link href="/register" className="text-primary hover:underline">
              Back to Registration
            </Link>
            <Link href="/login" className="text-primary hover:underline">
              Sign in
            </Link>
          </div>
        </CardContent>
      </Card>
    </AuthSplitLayout>
  );
}
