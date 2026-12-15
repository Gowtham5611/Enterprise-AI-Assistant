import Link from "next/link";
import { AuthSplitLayout } from "@/components/auth-split-layout";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";

export default function PrivacyPage() {
  return (
    <AuthSplitLayout>
      <Card className="border-border/80 shadow-md">
        <CardHeader className="space-y-1.5">
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Privacy Notice
          </h1>
          <CardDescription>
            Plain-language privacy template for administrator and compliance review prior to external
            rollout.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-xs leading-relaxed text-muted-foreground">
          <section className="space-y-1">
            <h2 className="text-sm font-semibold text-foreground">1. What We Store</h2>
            <p>
              The platform stores account metadata (name, work email, role, department, status, usage
              counters), uploaded documents and derived preview assets, conversation messages, audit
              logs, and vector chunks tagged with owner and visibility permissions.
            </p>
          </section>
          <section className="space-y-1">
            <h2 className="text-sm font-semibold text-foreground">2. External AI Provider Processing</h2>
            <p>
              When cloud model providers (such as Gemini or Groq) are configured, relevant text chunks,
              questions, and uploaded images are transmitted over encrypted TLS solely to produce
              embeddings, structured vision extractions, or grounded chat responses. EXIF/GPS camera
              metadata is stripped from derived copies during ingestion.
            </p>
          </section>
          <section className="space-y-1">
            <h2 className="text-sm font-semibold text-foreground">3. Retention &amp; Deletion</h2>
            <p>
              Chat attachments expire automatically after 24 hours in S3 storage (`uploads/chat/`).
              Uploaded source documents and generated reports are retained according to configured
              object-storage lifecycle rules or until deleted by the document owner or administrator,
              which removes database records and indexed vector chunks.
            </p>
          </section>
          <div className="flex gap-4 border-t border-border/70 pt-4 text-xs font-medium">
            <Link href="/terms" className="text-primary hover:underline">
              Terms of Service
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
