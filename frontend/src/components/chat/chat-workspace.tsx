"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Bot,
  Check,
  Copy,
  Download,
  FileText,
  History,
  MessageSquare,
  MessageSquarePlus,
  Pencil,
  RotateCcw,
  Search,
  Send,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { DocumentViewer } from "@/components/documents/document-viewer";
import { MarkdownContent } from "@/components/markdown-content";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, Drawer } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { API_BASE_URL, ApiClientError, apiFetch, refreshAccessToken } from "@/lib/api";
import { formatLatexMath } from "@/lib/math";
import { cn } from "@/lib/utils";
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

function isMissingEvidence(text: string): boolean {
  const lower = text.toLowerCase();
  return (
    lower.includes("could not find this in the available documents") ||
    lower.includes("not found in the available documents") ||
    lower.includes("not found in your documents") ||
    lower.includes("no relevant information was found")
  );
}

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
        <div className="max-w-[85%] sm:max-w-[75%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-sm text-primary-foreground shadow-sm">
          {message.content}
        </div>
      </div>
    );
  }

  const missingEvidence = message.content ? isMissingEvidence(message.content) : false;

  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-2xl border p-4 shadow-sm",
        missingEvidence
          ? "border-amber-300/80 bg-amber-50/70 dark:border-amber-800/60 dark:bg-amber-950/25"
          : "border-border/80 bg-card"
      )}
    >
      <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
        <span className="flex h-6 w-6 items-center justify-center rounded-md bg-primary/10 text-primary">
          {missingEvidence ? (
            <AlertTriangle className="h-3.5 w-3.5 text-amber-700 dark:text-amber-300" aria-hidden="true" />
          ) : (
            <Bot className="h-3.5 w-3.5" aria-hidden="true" />
          )}
        </span>
        <span className="text-foreground font-semibold">
          {missingEvidence ? "No Matching Evidence" : "Enterprise Assistant"}
        </span>
        {missingEvidence && (
          <Badge variant="warning" className="text-[10px]">
            Strict Grounding
          </Badge>
        )}
      </div>

      <MarkdownContent content={formatLatexMath(message.content || "...")} />

      {message.debug_info?.sql_result && (
        <div className="rounded-xl border border-border bg-surface-subtle p-3 text-xs space-y-2">
          <div>
            <p className="font-semibold text-foreground mb-1">Generated SQL</p>
            <pre className="overflow-x-auto rounded-lg bg-card p-2.5 font-mono text-[11px] border border-border/60">
              {message.debug_info.sql_result.sql}
            </pre>
          </div>
          {message.debug_info.sql_result.rows.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-[11px]">
                <thead>
                  <tr className="border-b border-border">
                    {message.debug_info.sql_result.columns.map((col) => (
                      <th key={col} className="px-2 py-1 text-left font-medium">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {message.debug_info.sql_result.rows.slice(0, 20).map((r, ri) => (
                    <tr key={ri} className="border-b border-border/50 last:border-0">
                      {r.map((cell, ci) => (
                        <td key={ci} className="px-2 py-1 font-mono">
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
        <div className="flex flex-wrap items-center gap-1.5 border-t border-border/70 pt-2.5">
          <span className="mr-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Sources
          </span>
          {message.citations.map((c, idx) => (
            <button
              key={`${c.document_id}-${c.page}-${idx}`}
              type="button"
              onClick={() => onSelectCitation(c)}
              className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:bg-primary/10 hover:text-primary"
            >
              <FileText className="h-3 w-3 text-primary" aria-hidden="true" />
              <span>
                {c.filename}, p.{c.page}
              </span>
            </button>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-1 pt-1 text-muted-foreground">
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-label="Copy answer"
          onClick={handleCopy}
          title="Copy answer"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
        </Button>
        {onFeedback && message.id && !message.id.startsWith("temp-") && (
          <>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label="Thumbs up"
              onClick={() => onFeedback(message.id, "up")}
              title="Helpful answer"
            >
              <ThumbsUp className="h-3.5 w-3.5" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label="Thumbs down"
              onClick={() => onFeedback(message.id, "down")}
              title="Report issue"
            >
              <ThumbsDown className="h-3.5 w-3.5" />
            </Button>
          </>
        )}
        {onRegenerate && (
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Regenerate"
            onClick={onRegenerate}
            title="Regenerate response"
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
            type="button"
            variant="ghost"
            size="sm"
            className="ml-auto h-7 px-2.5 text-[11px]"
            onClick={() => setShowInspector((v) => !v)}
          >
            {showInspector ? "Hide Inspector" : "Retrieval Inspector"}
          </Button>
        )}
      </div>

      {showInspector && message.debug_info && (
        <div className="mt-1 rounded-xl border border-border bg-surface-subtle p-3 text-xs space-y-2">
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
            <div className="flex flex-wrap gap-3 font-mono text-[11px] text-muted-foreground">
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
            <div className="space-y-1.5">
              <strong>Reranked Chunks ({message.debug_info.reranked.length}):</strong>
              {message.debug_info.reranked.map((rc, idx) => (
                <div key={idx} className="rounded-lg border border-border bg-card p-2">
                  <div className="flex justify-between font-medium">
                    <span>
                      {rc.filename} p.{rc.page}{" "}
                      {rc.chunk_type && rc.chunk_type !== "content" ? `[${rc.chunk_type}]` : ""}
                      {rc.is_placeholder ? " [placeholder-downweighted]" : ""}
                    </span>
                    <span className="font-mono">score {rc.score}</span>
                  </div>
                  {rc.snippet && (
                    <p className="mt-1 text-[11px] text-muted-foreground line-clamp-2">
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

export function ChatWorkspace({
  conversationId: rawConversationId,
}: {
  conversationId?: string;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const conversationId = React.useMemo(() => {
    if (rawConversationId && rawConversationId !== "index") return rawConversationId;
    if (pathname && pathname.startsWith("/chat/")) {
      const seg = pathname.slice("/chat/".length).split("/")[0];
      if (seg && seg !== "index") return seg;
    }
    return undefined;
  }, [rawConversationId, pathname]);

  const queryClient = useQueryClient();
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);

  const [messages, setMessages] = React.useState<ChatMessageItem[]>([]);
  const [input, setInput] = React.useState("");
  const [convSearch, setConvSearch] = React.useState("");
  const [historyOpen, setHistoryOpen] = React.useState(false);
  const [streaming, setStreaming] = React.useState(false);
  const [streamStage, setStreamStage] = React.useState<string>("");
  const [detailMode, setDetailMode] = React.useState<"concise" | "detailed">("concise");
  const [llmError, setLlmError] = React.useState<string | null>(null);
  const [activeCitation, setActiveCitation] = React.useState<CitationItem | null>(null);
  const [feedbackModal, setFeedbackModal] = React.useState<{
    messageId: string;
    rating: "up" | "down";
  } | null>(null);
  const [feedbackComment, setFeedbackComment] = React.useState("");
  const [renameTarget, setRenameTarget] = React.useState<ConversationSummary | null>(null);
  const [renameValue, setRenameValue] = React.useState("");
  const abortRef = React.useRef<AbortController | null>(null);
  const scrollRef = React.useRef<HTMLDivElement | null>(null);
  const stickyScrollRef = React.useRef(true);

  React.useEffect(() => {
    try {
      const saved = window.sessionStorage.getItem(`chat_mode_${user?.id || "anon"}`);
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

  const submitRename = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!renameTarget || !renameValue.trim()) return;
    try {
      await apiFetch(`/chat/conversations/${renameTarget.id}`, {
        method: "PATCH",
        body: JSON.stringify({ title: renameValue.trim() }),
      });
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
      setRenameTarget(null);
      toast.success("Conversation renamed");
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
          router.push("/login?reason=expired");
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
    if (lastUser) sendQuestion(lastUser.content);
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

  const filteredConvs = React.useMemo(() => {
    const q = convSearch.trim().toLowerCase();
    const list = convsQuery.data ?? [];
    return q ? list.filter((c) => c.title.toLowerCase().includes(q)) : list;
  }, [convsQuery.data, convSearch]);

  const renderConversationList = () => (
    <div className="flex h-full flex-col gap-3">
      <Button
        type="button"
        className="w-full justify-start"
        size="sm"
        onClick={() => {
          setHistoryOpen(false);
          router.push("/chat");
        }}
      >
        <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
        New Chat
      </Button>
      <div className="relative">
        <Search
          className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground"
          aria-hidden="true"
        />
        <Input
          aria-label="Search conversations"
          placeholder="Search threads..."
          className="h-8 pl-8 text-xs"
          value={convSearch}
          onChange={(e) => setConvSearch(e.target.value)}
        />
      </div>
      <div className="flex-1 space-y-1 overflow-y-auto pr-0.5">
        {filteredConvs.length === 0 ? (
          <p className="py-6 text-center text-xs text-muted-foreground">
            No conversations found.
          </p>
        ) : (
          filteredConvs.map((c) => (
            <div
              key={c.id}
              className={cn(
                "group flex items-center justify-between rounded-lg px-2.5 py-2 text-xs transition-colors",
                c.id === conversationId
                  ? "bg-primary/10 text-primary font-medium"
                  : "text-foreground hover:bg-accent"
              )}
            >
              <Link
                href={`/chat/${c.id}`}
                onClick={() => setHistoryOpen(false)}
                className="flex min-w-0 flex-1 items-center gap-2 pr-1"
              >
                <MessageSquare className="h-3.5 w-3.5 shrink-0 opacity-60" aria-hidden="true" />
                <span className="truncate">{c.title}</span>
              </Link>
              <div className="flex shrink-0 items-center gap-1 opacity-70 sm:opacity-0 sm:group-hover:opacity-100">
                <button
                  type="button"
                  aria-label={`Rename ${c.title}`}
                  onClick={() => {
                    setRenameTarget(c);
                    setRenameValue(c.title);
                  }}
                  className="rounded p-1 hover:bg-background"
                >
                  <Pencil className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  aria-label={`Delete ${c.title}`}
                  onClick={() => deleteConv.mutate(c.id)}
                  className="rounded p-1 hover:bg-background text-destructive"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );

  return (
    <AuthGuard>
      <AppShell>
        <div className="flex h-[calc(100vh-11.5rem)] min-h-[520px] gap-4">
          {/* Desktop Conversation Sidebar */}
          <aside
            aria-label="Conversation history"
            className="hidden w-72 shrink-0 flex-col rounded-xl border border-border/80 bg-card p-3 lg:flex"
          >
            {renderConversationList()}
          </aside>

          {/* Main Chat Panel */}
          <section
            aria-label="Chat workspace"
            className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-border/80 bg-card shadow-sm"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/80 px-4 py-3">
              <div className="flex min-w-0 items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="lg:hidden h-8 px-2.5"
                  onClick={() => setHistoryOpen(true)}
                  aria-label="Open conversation history"
                >
                  <History className="h-3.5 w-3.5" aria-hidden="true" />
                  <span className="hidden sm:inline">History</span>
                </Button>
                <h1 className="truncate text-sm font-semibold sm:text-base">
                  {detailQuery.data?.title || "Enterprise AI Chat"}
                </h1>
                <Badge variant="info" className="hidden sm:inline-flex text-[10px]">
                  Document-Grounded
                </Badge>
              </div>

              {conversationId && (
                <a
                  href={`${API_BASE_URL}/chat/conversations/${conversationId}/export`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden="true" />
                  Export MD
                </a>
              )}
            </div>

            <div
              ref={scrollRef}
              onScroll={(e) => {
                const el = e.currentTarget;
                stickyScrollRef.current =
                  el.scrollHeight - el.scrollTop - el.clientHeight < 60;
              }}
              className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-5"
            >
              {(() => {
                const items = docsStatusQuery.data?.items ?? [];
                const pending = items.filter((d) =>
                  ["queued", "parsing", "chunking", "embedding"].includes(d.status)
                );
                const indexedCount = items.filter((d) => d.status === "indexed").length;
                if (pending.length === 0) return null;
                return (
                  <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-100">
                    <strong>{indexedCount} searchable doc(s).</strong> Still indexing:{" "}
                    {pending
                      .slice(0, 3)
                      .map((d) => `${d.filename} (${d.progress_percent ?? 0}%)`)
                      .join(", ")}
                  </div>
                );
              })()}

              {(llmError || healthQuery.data?.checks?.llm?.status === "error") && (
                <div className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                  <strong>LLM unavailable:</strong>{" "}
                  {llmError ||
                    healthQuery.data?.checks?.llm?.detail ||
                    "Configure an API key or local provider."}
                </div>
              )}

              {messages.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center gap-5 py-6 text-center">
                  <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                    <Sparkles className="h-6 w-6" aria-hidden="true" />
                  </div>
                  <div className="space-y-1.5">
                    <h2 className="text-base font-semibold text-foreground">
                      Ask your permitted company documents
                    </h2>
                    <p className="max-w-md text-xs text-muted-foreground leading-relaxed">
                      Every answer is grounded in indexed files with clickable page citations.
                      If the answer isn&apos;t present, the assistant refuses cleanly.
                    </p>
                  </div>
                  <div className="grid w-full max-w-2xl gap-2.5 sm:grid-cols-2">
                    {SUGGESTED_QUESTIONS.map((q) => (
                      <button
                        key={q}
                        type="button"
                        onClick={() => sendQuestion(q)}
                        className="rounded-xl border border-border/80 bg-surface-subtle/50 p-3.5 text-left text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:bg-accent"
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
              <div className="flex items-center gap-2 border-t border-border/60 bg-surface-subtle/60 px-4 py-1.5 text-xs text-muted-foreground">
                <span className="h-2 w-2 rounded-full bg-primary animate-pulse" aria-hidden="true" />
                <span className="capitalize">{streamStage}...</span>
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendQuestion(input);
              }}
              className="flex flex-wrap items-center gap-2 border-t border-border/80 bg-card p-3"
            >
              <Button
                type="button"
                variant={detailMode === "detailed" ? "default" : "outline"}
                size="sm"
                className="shrink-0"
                onClick={() =>
                  setDetailMode((m) => {
                    const next = m === "concise" ? "detailed" : "concise";
                    try {
                      window.sessionStorage.setItem(`chat_mode_${user?.id || "anon"}`, next);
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
                aria-label="Ask a question about your documents"
                className="min-w-0 flex-1"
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
          </section>
        </div>

        {/* Mobile Conversation History Drawer */}
        <Drawer
          open={historyOpen}
          onClose={() => setHistoryOpen(false)}
          side="left"
          title="Conversations"
          subtitle="Search or switch threads"
        >
          {renderConversationList()}
        </Drawer>

        {/* Citation Source Evidence Drawer */}
        <Drawer
          open={Boolean(activeCitation)}
          onClose={() => setActiveCitation(null)}
          side="right"
          title={activeCitation?.filename || "Citation"}
          subtitle={
            activeCitation
              ? `Page ${activeCitation.page} · Score ${activeCitation.score}`
              : undefined
          }
          className="max-w-lg"
        >
          {activeCitation && (
            <div className="flex h-full flex-col gap-3">
              <div className="max-h-32 overflow-y-auto rounded-lg border border-border bg-surface-subtle p-3 text-xs text-foreground leading-relaxed">
                {activeCitation.snippet}
              </div>
              <div className="flex-1 min-h-[340px]">
                <DocumentViewer
                  documentId={activeCitation.document_id}
                  filename={activeCitation.filename}
                  mime="application/pdf"
                  pageCount={
                    citationDocQuery.data?.extracted_pages?.length || activeCitation.page
                  }
                  initialPage={activeCitation.page}
                  highlightText={activeCitation.snippet}
                  extractedPages={citationDocQuery.data?.extracted_pages || []}
                />
              </div>
            </div>
          )}
        </Drawer>

        {/* Rename Conversation Dialog */}
        <Dialog
          open={Boolean(renameTarget)}
          onClose={() => setRenameTarget(null)}
          title="Rename Conversation"
        >
          <form onSubmit={submitRename} className="space-y-4">
            <Input
              label="Conversation Title"
              value={renameValue}
              onChange={(e) => setRenameValue(e.target.value)}
              required
            />
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setRenameTarget(null)}>
                Cancel
              </Button>
              <Button type="submit">Save</Button>
            </div>
          </form>
        </Dialog>

        {/* Feedback Dialog */}
        <Dialog
          open={Boolean(feedbackModal)}
          onClose={() => setFeedbackModal(null)}
          title={
            feedbackModal
              ? `Submit Feedback (${feedbackModal.rating === "up" ? "Helpful" : "Needs improvement"})`
              : "Submit Feedback"
          }
        >
          <div className="space-y-4">
            <Textarea
              label="Comment (optional)"
              placeholder="Share what was helpful or what could be improved..."
              value={feedbackComment}
              onChange={(e) => setFeedbackComment(e.target.value)}
            />
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" onClick={() => setFeedbackModal(null)}>
                Cancel
              </Button>
              <Button type="button" onClick={submitFeedback}>
                Submit
              </Button>
            </div>
          </div>
        </Dialog>
      </AppShell>
    </AuthGuard>
  );
}
