import { ChatWorkspace } from "@/components/chat/chat-workspace";

export function generateStaticParams() {
  return [{ id: "index" }];
}

export default function ChatDetailPage({
  params,
}: {
  params: { id: string };
}) {
  return <ChatWorkspace conversationId={params.id} />;
}
