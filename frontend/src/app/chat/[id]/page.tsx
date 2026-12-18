import dynamic from "next/dynamic";

const ChatWorkspace = dynamic(
  () => import("@/components/chat/chat-workspace").then((m) => m.ChatWorkspace),
  {
    loading: () => (
      <div className="flex min-h-[60vh] items-center justify-center p-6 text-xs text-muted-foreground">
        Loading chat workspace...
      </div>
    ),
  }
);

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
