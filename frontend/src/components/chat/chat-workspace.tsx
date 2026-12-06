"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Copy,
  Download,
  FileText,
  MessageSquarePlus,
  Pencil,
  RotateCcw,
  Send,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { API_BASE_URL, ApiClientError, apiFetch, refreshAccessToken } from "@/lib/api";
import { useAuthStore } from "@/store/auth";

export interface CitationItem {
  document_id: string;
  doc_version?: string | null;
  filename: string;
  page: number;
  section_title?: string | null;
  snippet: string;
  highlight_start?: number;
  highlight_end?: number;
  score: number;
  chunk_type?: string;
  image_path?: string | null;
  bbox?: number[] | null;
}

export interface RetrievalDebugInfo {
  cache_hit?: boolean;
  model_name?: string;
  detail_mode?: string;
  query_type?: string;
  rewritten_query?: string;
  expanded_queries?: string[];
  timings?: {
    classify_ms?: number;
    retrieve_ms?: number;
    rerank_ms?: number;
    first_token_ms?: number;
    total_ms?: number;
  };
  faithfulness_score?: number;
  faithfulness_reason?: string;
  candidates?: Array<{
    filename: string;
    page: number;
    chunk_type?: string;
    is_placeholder?: boolean;
    score: number;
  }>;
  reranked?: Array<{
    filename: string;
    page: number;
    section_title?: string | null;
    chunk_type?: string;
    is_placeholder?: boolean;
    score: number;
    snippet?: string;
  }>;
  sql_result?: {
    sql: string;
    columns: string[];
    rows: unknown[][];
  };
}

export interface ChatMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: CitationItem[];
  latency_ms?: number;
  model_name?: string;
  debug_info?: RetrievalDebugInfo;
}

interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

interface ConversationDetail extends ConversationSummary {
  messages: ChatMessageItem[];
}

const SUGGESTED_QUESTIONS = [
  "How many paid leaves can an employee take in a year?",
  "Analyze the annual report and summarize revenue growth",
  "What are the core company rules and code of conduct?",
  "Summarize the key milestones in the project report",
];

export function ChatMessageBubble({
  message,
  onSelectCitation,
  onFeedback,
  onRegenerate,
}: {
  message: ChatMessageItem;
  onSelectCitation: (c: CitationItem) => void;
  onFeedback?: (messageId: string, rating: "up" | "down") => void;
  onRegenerate?: () => void;
}) {
  const [copied, setCopied] = React.useState(false);
  const [showInspector, setShowInspector] = React.useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl bg-primary px-4 py-2.5 text-sm text-primary-foreground">
          {message.content}
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2 rounded-xl border bg-card p-4 shadow-sm">
      <div className="prose prose-sm dark:prose-invert max-w-none">
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkMath]}
          rehypePlugins={[rehypeKatex]}
          components={{
            table: ({ children }) => (
              <div className="my-2 overflow-x-auto">
                <table className="w-full border-collapse border border-border text-xs">
                  {children}
                </table>
              </div>
            ),
            th: ({ children }) => (
              <th className="border border-border bg-muted/60 px-2.5 py-1.5 text-left font-semibold">
                {children}
              </th>
            ),
            td: ({ children }) => (
              <td className="border border-border px-2.5 py-1.5">{children}</td>
            ),
          }}
        >
          {message.content || "..."}
        </ReactMarkdown>
      </div>

      {message.debug_info?.sql_result && (
        <div className="rounded-md border bg-muted/40 p-2.5 text-xs space-y-2">
          <div>
            <p className="font-semibold text-foreground mb-1">Generated SQL</p>
            <pre className="overflow-x-auto rounded bg-background p-2 text-[11px]">
              {message.debug_info.sql_result.sql}
            </pre>
          </div>
          {message.debug_info.sql_result.rows.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-[11px]">
                <thead>
                  <tr className="border-b">
                    {message.debug_info.sql_result.columns.map((col) => (
                      <th key={col} className="px-2 py-1 text-left font-medium">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {message.debug_info.sql_result.rows.slice(0, 20).map((r, ri) => (
                    <tr key={ri} className="border-b last:border-0">
                      {r.map((cell, ci) => (
                        <td key={ci} className="px-2 py-1">
                          {String(cell ?? "")}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {message.citations && message.citations.length > 0 && (
        <div className="flex flex-wrap gap-1.5 pt-2 border-t">
          {message.citations.map((c, idx) => (
            <button
              key={`${c.document_id}-${c.page}-${idx}`}
              type="button"
              onClick={() => onSelectCitation(c)}
              className="inline-flex items-center gap-1 rounded-full border bg-secondary/60 px-2.5 py-0.5 text-xs font-medium hover:bg-secondary"
            >
              <FileText className="h-3 w-3 text-primary" />
              <span>
                {c.filename}, p.{c.page}
              </span>
            </button>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-1 pt-1 text-muted-foreground">
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7"
          aria-label="Copy answer"
          onClick={handleCopy}
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
        </Button>
        {onFeedback && message.id && !message.id.startsWith("temp-") && (
          <>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              aria-label="Thumbs up"
              onClick={() => onFeedback(message.id, "up")}
            >
              <ThumbsUp className="h-3.5 w-3.5" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7"
              aria-label="Thumbs down"
              onClick={() => onFeedback(message.id, "down")}
            >
              <ThumbsDown className="h-3.5 w-3.5" />
            </Button>
          </>
        )}
        {onRegenerate && (
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7"
            aria-label="Regenerate"
            onClick={onRegenerate}
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </Button>
        )}
        {(message.model_name || message.debug_info?.model_name) && (
          <span className="ml-2 text-[11px] text-muted-foreground">
            answer generated by{" "}
            <strong className="font-medium text-foreground">
              {message.model_name || message.debug_info?.model_name}
            </strong>
          </span>
        )}
        {message.debug_info && (
          <Button
            variant="ghost"
            size="sm"
            className="ml-auto h-6 px-2 text-[11px]"
            onClick={() => setShowInspector((v) => !v)}
          >
            {showInspector ? "Hide Inspector" : "Retrieval Inspector"}
          </Button>
        )}
      </div>

      {showInspector && message.debug_info && (
        <div className="mt-2 rounded-md border bg-muted/40 p-3 text-xs space-y-2">
          <div className="flex flex-wrap gap-3 text-muted-foreground">
            <span>
              <strong>Query Type:</strong> {message.debug_info.query_type || "n/a"}
            </span>
            <span>
              <strong>Rewritten:</strong> {message.debug_info.rewritten_query || "n/a"}
            </span>
            {typeof message.debug_info.faithfulness_score === "number" && (
              <span>
                <strong>Faithfulness:</strong>{" "}
                {message.debug_info.faithfulness_score.toFixed(2)}
              </span>
            )}
          </div>
          {message.debug_info.timings && (
            <div className="flex flex-wrap gap-3 text-[11px] text-muted-foreground">
              <span>classify: {message.debug_info.timings.classify_ms ?? 0}ms</span>
              <span>retrieve: {message.debug_info.timings.retrieve_ms ?? 0}ms</span>
              <span>rerank: {message.debug_info.timings.rerank_ms ?? 0}ms</span>
              <span>first token: {message.debug_info.timings.first_token_ms ?? 0}ms</span>
              <span>total: {message.debug_info.timings.total_ms ?? 0}ms</span>
            </div>
          )}
          {message.debug_info.expanded_queries &&
            message.debug_info.expanded_queries.length > 0 && (
              <div>
                <strong>Expanded Queries:</strong>{" "}
                {message.debug_info.expanded_queries.join(" | ")}
              </div>
            )}
          {message.debug_info.reranked && message.debug_info.reranked.length > 0 && (
            <div className="space-y-1">
              <strong>Reranked Chunks ({message.debug_info.reranked.length}):</strong>
              {message.debug_info.reranked.map((rc, idx) => (
                <div key={idx} className="rounded border bg-background p-1.5">
                  <div className="flex justify-between font-medium">
                    <span>
                      {rc.filename} p.{rc.page}{" "}
                      {rc.chunk_type && rc.chunk_type !== "content" ? `[${rc.chunk_type}]` : ""}
                      {rc.is_placeholder ? " [placeholder-downweighted]" : ""}
                    </span>
                    <span>score {rc.score}</span>
                  </div>
                  {rc.snippet && (
                    <p className="mt-0.5 text-[11px] text-muted-foreground line-clamp-2">
                      {rc.snippet}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function ChatWorkspace({ conversationId }: { conversationId?: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const accessToken = useAuthStore((s) => s.accessToken);

  const [messages, setMessages] = React.useState<ChatMessageItem[]>([]);
  const [input, setInput] = React.useState("");
  const [streaming, setStreaming] = React.useState(false);
  const [streamStage, setStreamStage] = React.useState<string>("");
  const user = useAuthStore((s) => s.user);
  const [detailMode, setDetailMode] = React.useState<"concise" | "detailed">("concise");
  const [llmError, setLlmError] = React.useState<string | null>(null);
  const [activeCitation, setActiveCitation] = React.useState<CitationItem | null>(null);
  const [feedbackModal, setFeedbackModal] = React.useState<{
    messageId: string;
    rating: "up" | "down";
  } | null>(null);
  const [feedbackComment, setFeedbackComment] = React.useState("");
  const abortRef = React.useRef<AbortController | null>(null);
  const scrollRef = React.useRef<HTMLDivElement | null>(null);
  const stickyScrollRef = React.useRef(true);

  React.useEffect(() => {
    try {
      const saved = window.localStorage.getItem(`chat_mode_${user?.id || "anon"}`);
      if (saved === "concise" || saved === "detailed") {
        setDetailMode(saved);
      }
    } catch {
      // ignore storage errors
    }
  }, [user?.id]);

  React.useEffect(() => {
    if (stickyScrollRef.current && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, streamStage]);

  const healthQuery = useQuery({
    queryKey: ["health-deep"],
    queryFn: () =>
      apiFetch<{
        status: string;
        checks: Record<string, { status: string; detail?: string; model?: string; provider?: string }>;
      }>("/health/deep"),
    retry: false,
  });

  const docsStatusQuery = useQuery({
    queryKey: ["chat-docs-status"],
    queryFn: () =>
      apiFetch<{
        items: Array<{
          id: string;
          filename: string;
          status: string;
          progress_percent?: number;
        }>;
      }>("/documents?page_size=50"),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return items.some((d) =>
        ["queued", "parsing", "chunking", "embedding"].includes(d.status)
      )
        ? 4000
        : false;
    },
    retry: false,
  });

  const citationDocQuery = useQuery({
    queryKey: ["citation-doc", activeCitation?.document_id],
    enabled: Boolean(activeCitation?.document_id),
    queryFn: () =>
      apiFetch<{
        id: string;
        extracted_pages?: Array<{ page: number; text: string; section_title?: string | null }>;
      }>(`/documents/${activeCitation?.document_id}`),
  });

  const convsQuery = useQuery({
    queryKey: ["conversations"],
    queryFn: () => apiFetch<ConversationSummary[]>("/chat/conversations"),
  });

  const detailQuery = useQuery({
    queryKey: ["conversation", conversationId],
    enabled: Boolean(conversationId),
    queryFn: () =>
      apiFetch<ConversationDetail>(`/chat/conversations/${conversationId}`),
  });

  React.useEffect(() => {
    if (detailQuery.data) {
      setMessages(detailQuery.data.messages);
    } else if (!conversationId) {
      setMessages([]);
    }
  }, [detailQuery.data, conversationId]);

  const deleteConv = useMutation({
    mutationFn: (id: string) =>
      apiFetch<{ message: string }>(`/chat/conversations/${id}`, {
        method: "DELETE",
      }),
    onSuccess: (_d, deletedId) => {
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
      if (deletedId === conversationId) {
        router.push("/chat");
      }
      toast.success("Conversation deleted");
    },
  });

  const renameConv = async (conv: ConversationSummary) => {
    const next = window.prompt("Rename conversation:", conv.title);
    if (!next || !next.trim()) return;
    try {
      await apiFetch(`/chat/conversations/${conv.id}`, {
        method: "PATCH",
        body: JSON.stringify({ title: next.trim() }),
      });
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
    } catch {
      toast.error("Rename failed");
    }
  };

  const sendQuestion = async (questionText: string) => {
    const q = questionText.trim();
    if (!q || streaming) return;

    setInput("");
    const userMsg: ChatMessageItem = {
      id: `temp-u-${Date.now()}`,
      role: "user",
      content: q,
      citations: [],
    };
    const assistantMsgId = `temp-a-${Date.now()}`;
    const assistantPlaceholder: ChatMessageItem = {
      id: assistantMsgId,
      role: "assistant",
      content: "",
      citations: [],
    };
    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    stickyScrollRef.current = true;
    setStreamStage("searching documents");
    setStreaming(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const doFetch = (tok: string | null) =>
        fetch(`${API_BASE_URL}/chat`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(tok ? { Authorization: `Bearer ${tok}` } : {}),
          },
          body: JSON.stringify({
            question: q,
            conversation_id: conversationId ?? null,
            detail_mode: detailMode,
            mode: detailMode,
          }),
          signal: controller.signal,
        });

      let res = await doFetch(useAuthStore.getState().accessToken || accessToken);
      if (res.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed?.access_token) {
          res = await doFetch(refreshed.access_token);
        } else {
          toast.error("Session expired — please sign in again");
          router.push("/login");
          return;
        }
      }

      if (!res.ok || !res.body) {
        throw new Error(`Chat failed (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const rawLine of lines) {
          const line = rawLine.trimEnd();
          if (line.startsWith("event: ")) {
            currentEvent = line.slice(7).trim();
          } else if (line.startsWith("data: ")) {
            const payload = JSON.parse(line.slice(6));
            if (currentEvent === "status") {
              setStreamStage(String(payload.stage || ""));
            } else if (currentEvent === "token") {
              setStreamStage("");
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId
                    ? { ...m, content: m.content + payload.token }
                    : m
                )
              );
            } else if (currentEvent === "replace") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId ? { ...m, content: payload.content || "" } : m
                )
              );
            } else if (currentEvent === "citations") {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId
                    ? { ...m, citations: payload.citations || [] }
                    : m
                )
              );
            } else if (currentEvent === "done") {
              setLlmError(null);
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId
                    ? {
                        ...m,
                        id: payload.message_id,
                        model_name: payload.model_name,
                        debug_info: payload.debug_info,
                      }
                    : m
                )
              );
              queryClient.invalidateQueries({ queryKey: ["conversations"] });
              if (!conversationId && payload.conversation_id) {
                router.replace(`/chat/${payload.conversation_id}`);
              }
            } else if (currentEvent === "error") {
              const msg = payload.message || "Chat error";
              setLlmError(msg);
              toast.error(msg);
            }
          }
        }
      }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        toast.error(err instanceof Error ? err.message : "Failed to stream answer");
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  };

  const handleStop = () => {
    abortRef.current?.abort();
    setStreaming(false);
  };

  const handleRegenerate = () => {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (lastUser) {
      sendQuestion(lastUser.content);
    }
  };

  const submitFeedback = async () => {
    if (!feedbackModal) return;
    try {
      await apiFetch("/feedback", {
        method: "POST",
        body: JSON.stringify({
          message_id: feedbackModal.messageId,
          rating: feedbackModal.rating,
          comment: feedbackComment || null,
        }),
      });
      toast.success("Feedback submitted");
      setFeedbackModal(null);
      setFeedbackComment("");
    } catch (err) {
      toast.error(err instanceof ApiClientError ? err.message : "Failed");
    }
  };

  return (
    <AuthGuard>
      <AppShell>
        <div className="flex h-[calc(100vh-7rem)] gap-4">
          {/* Conversations Sidebar */}
          <aside className="hidden w-64 shrink-0 flex-col rounded-lg border bg-card p-3 lg:flex">
            <Button
              className="mb-3 w-full justify-start gap-2"
              size="sm"
              onClick={() => router.push("/chat")}
            >
              <MessageSquarePlus className="h-4 w-4" />
              New Chat
            </Button>
            <div className="flex-1 space-y-1 overflow-y-auto">
              {(convsQuery.data ?? []).map((c) => (
                <div
                  key={c.id}
                  className={`group flex items-center justify-between rounded-md px-2 py-1.5 text-xs ${
                    c.id === conversationId
                      ? "bg-primary/10 text-primary font-medium"
                      : "hover:bg-accent"
                  }`}
                >
                  <Link href={`/chat/${c.id}`} className="truncate flex-1 pr-1">
                    {c.title}
                  </Link>
                  <div className="hidden gap-1 group-hover:flex">
                    <button
                      type="button"
                      aria-label="Rename"
                      onClick={() => renameConv(c)}
                    >
                      <Pencil className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      aria-label="Delete"
                      onClick={() => deleteConv.mutate(c.id)}
                    >
                      <Trash2 className="h-3 w-3 text-destructive" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </aside>

          {/* Main Chat Area */}
          <div className="flex min-w-0 flex-1 flex-col rounded-lg border bg-card">
            <div className="flex items-center justify-between border-b px-4 py-2.5">
              <div className="flex items-center gap-2">
                <h1 className="text-sm font-semibold">
                  {detailQuery.data?.title || "Enterprise AI Chat"}
                </h1>
                <Badge variant="outline" className="text-[10px]">
                  Document-Grounded
                </Badge>
              </div>
              {conversationId && (
                <a
                  href={`${API_BASE_URL}/chat/conversations/${conversationId}/export`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                >
                  <Download className="h-3.5 w-3.5" />
                  Export MD
                </a>
              )}
            </div>

            <div
              ref={scrollRef}
              onScroll={(e) => {
                const el = e.currentTarget;
                const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
                stickyScrollRef.current = nearBottom;
              }}
              className="flex-1 space-y-4 overflow-y-auto p-4"
            >
              {(() => {
                const items = docsStatusQuery.data?.items ?? [];
                const pending = items.filter((d) =>
                  ["queued", "parsing", "chunking", "embedding"].includes(d.status)
                );
                const indexedCount = items.filter((d) => d.status === "indexed").length;
                if (pending.length === 0) return null;
                return (
                  <div className="rounded-md border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200">
                    <strong>{indexedCount} searchable doc(s).</strong> Still indexing:{" "}
                    {pending
                      .slice(0, 3)
                      .map((d) => `${d.filename} (${d.progress_percent ?? 0}%)`)
                      .join(", ")}
                  </div>
                );
              })()}
              {(llmError || healthQuery.data?.checks?.llm?.status === "error") && (
                <div className="rounded-md border border-destructive/50 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                  <strong>LLM unavailable:</strong>{" "}
                  {llmError ||
                    healthQuery.data?.checks?.llm?.detail ||
                    "Start Ollama or set GEMINI_API_KEY in .env."}
                </div>
              )}
              {messages.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center gap-4 text-center">
                  <p className="max-w-md text-sm text-muted-foreground">
                    Ask questions about your company documents. Answers are strictly
                    grounded with page-level citations.
                  </p>
                  <div className="grid max-w-xl gap-2 sm:grid-cols-2">
                    {SUGGESTED_QUESTIONS.map((q) => (
                      <button
                        key={q}
                        type="button"
                        onClick={() => sendQuestion(q)}
                        className="rounded-lg border p-3 text-left text-xs hover:border-primary/50 hover:bg-accent"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((m, idx) => (
                  <ChatMessageBubble
                    key={m.id}
                    message={m}
                    onSelectCitation={(c) => setActiveCitation(c)}
                    onFeedback={(messageId, rating) =>
                      setFeedbackModal({ messageId, rating })
                    }
                    onRegenerate={
                      m.role === "assistant" && idx === messages.length - 1
                        ? handleRegenerate
                        : undefined
                    }
                  />
                ))
              )}
            </div>

              {streaming && streamStage && (
                <div className="flex items-center gap-2 text-xs text-muted-foreground animate-pulse px-1">
                  <span>⏳ {streamStage}...</span>
                </div>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  sendQuestion(input);
                }}
                className="flex items-center gap-2 border-t p-3"
              >
                <Button
                  type="button"
                  variant={detailMode === "detailed" ? "default" : "outline"}
                  size="sm"
                  className="shrink-0 text-xs"
                  onClick={() =>
                    setDetailMode((m) => {
                      const next = m === "concise" ? "detailed" : "concise";
                      try {
                        window.localStorage.setItem(`chat_mode_${user?.id || "anon"}`, next);
                      } catch {
                        // ignore
                      }
                      return next;
                    })
                  }
                  title="Toggle Concise (6 chunks) vs Detailed (15 chunks, structured headings)"
                >
                  {detailMode === "detailed" ? "Detailed" : "Concise"}
                </Button>
              <Input
                placeholder="Ask a question about your documents..."
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={streaming}
              />
              {streaming ? (
                <Button
                  type="button"
                  variant="destructive"
                  size="icon"
                  aria-label="Stop generating"
                  onClick={handleStop}
                >
                  <Square className="h-4 w-4" />
                </Button>
              ) : (
                <Button type="submit" size="icon" aria-label="Send message">
                  <Send className="h-4 w-4" />
                </Button>
              )}
            </form>
          </div>

          {/* Citation Side Panel */}
          {activeCitation && (
            <aside className="w-80 shrink-0 flex-col rounded-lg border bg-card p-4 hidden md:flex">
              <div className="flex items-center justify-between border-b pb-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">
                    {activeCitation.filename}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    Page {activeCitation.page} · Score {activeCitation.score}
                  </p>
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setActiveCitation(null)}
                >
                  <X className="h-4 w-4" />
                </Button>
              </div>
              <div className="mt-3 flex-1 overflow-y-auto text-xs leading-relaxed text-muted-foreground whitespace-pre-wrap space-y-3">
                <div>
                  {activeCitation.highlight_end &&
                  activeCitation.highlight_end > (activeCitation.highlight_start ?? 0) ? (
                    <>
                      <span>
                        {activeCitation.snippet.slice(0, activeCitation.highlight_start ?? 0)}
                      </span>
                      <mark className="rounded bg-amber-200/70 px-0.5 text-foreground dark:bg-amber-500/30">
                        {activeCitation.snippet.slice(
                          activeCitation.highlight_start ?? 0,
                          activeCitation.highlight_end
                        )}
                      </mark>
                      <span>
                        {activeCitation.snippet.slice(activeCitation.highlight_end)}
                      </span>
                    </>
                  ) : (
                    activeCitation.snippet
                  )}
                </div>
                {activeCitation.image_path && (
                  <div className="rounded border bg-background p-2">
                    <p className="mb-1 font-semibold text-foreground">
                      Extracted Figure / Table (p.{activeCitation.page})
                    </p>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={
                        activeCitation.image_path.startsWith("http")
                          ? activeCitation.image_path
                          : `${API_BASE_URL.replace(/\/api\/v1$/, "")}${activeCitation.image_path}`
                      }
                      alt={`Figure on page ${activeCitation.page}`}
                      className="max-h-64 w-full rounded object-contain"
                    />
                  </div>
                )}
                {(() => {
                  const exactPage = citationDocQuery.data?.extracted_pages?.find(
                    (p) => p.page === activeCitation.page
                  );
                  if (!exactPage?.text) return null;
                  return (
                    <div className="border-t pt-2">
                      <p className="mb-1 font-semibold text-foreground">
                        Full Page {activeCitation.page} Text
                      </p>
                      <p className="text-[11px]">{exactPage.text}</p>
                    </div>
                  );
                })()}
              </div>
            </aside>
          )}
        </div>

        {/* Feedback Modal */}
        {feedbackModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
            <div className="w-full max-w-sm rounded-lg border bg-card p-4 space-y-3 shadow-lg">
              <h3 className="text-sm font-semibold">
                Submit Feedback ({feedbackModal.rating === "up" ? "Helpful" : "Needs improvement"})
              </h3>
              <Input
                placeholder="Optional comment..."
                value={feedbackComment}
                onChange={(e) => setFeedbackComment(e.target.value)}
              />
              <div className="flex justify-end gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setFeedbackModal(null)}
                >
                  Cancel
                </Button>
                <Button size="sm" onClick={submitFeedback}>
                  Submit
                </Button>
              </div>
            </div>
          </div>
        )}
      </AppShell>
    </AuthGuard>
  );
}
