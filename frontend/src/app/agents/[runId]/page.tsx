import { AgentRunDetailClient } from "./agent-run-detail-client";

export function generateStaticParams() {
  return [{ runId: "index" }];
}

export default function AgentRunDetailPage({
  params,
}: {
  params: { runId: string };
}) {
  return <AgentRunDetailClient runId={params.runId} />;
}
