"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDown,
  Bot,
  Check,
  Copy,
  Download,
  FileSpreadsheet,
  FileText,
  History,
  MessageSquare,
  MessageSquarePlus,
  Paperclip,
  Pencil,
  QrCode,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import {
  DocumentScopeChips,
  DocumentScopeSelector,
  type ScopableDocument,
} from "@/components/chat/document-scope-selector";
import { MarkdownContent } from "@/components/markdown-content";
import { useStickToBottom } from "@/hooks/use-stick-to-bottom";
import { Badge } from "@/components/ui/badge";

const DocumentViewer = dynamic(
  () => import("@/components/documents/document-viewer").then((m) => m.DocumentViewer),
  { ssr: false }
);
const QrScannerDialog = dynamic(
  () => import("@/components/qr/qr-scanner-dialog").then((m) => m.QrScannerDialog),
  { ssr: false }
);
import { Button } from "@/components/ui/button";
import { Dialog, Drawer } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  API_BASE_URL,
  ApiClientError,
  apiFetch,
  refreshAccessToken,
  uploadChatAttachmentWithPresignedFallback,
  type ChatAttachmentUploadResult,
} from "@/lib/api";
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
  source_type?: string;
  image_path?: string | null;
  image_key?: string | null;
  caption?: string | null;
  bbox?: number[] | null;
}

export interface RetrievalDebugInfo {
  cache_hit?: boolean;
  model_name?: string;
  detail_mode?: string;
  query_type?: string;
  rewritten_query?: string;
  expanded_queries?: string[];
  searchable_docs_count?: number;
  document_ids?: string[];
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
  verification_status?: "verified" | "partially_verified" | "unverified" | string;
  answer_mode?: "ground_only" | "general_knowledge";
  searched_docs_count?: number;
  attachments?: Array<{ storage_key: string; filename: string; mime_type?: string }>;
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
  answer_mode?: "ground_only" | "general_knowledge";
  document_ids?: string[];
  messages: ChatMessageItem[];
}

const SOURCE_TYPE_LABELS: Record<string, string> = {
  ocr: "OCR",
  figure: "Figure",
  chart: "Chart",
  table_image: "Table",
  qr: "QR",
  attachment: "Attachment",
};

function extractMarkdownTableCsv(markdown: string): string | null {
  const lines = markdown
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l.includes("|") && !/^\|?[\s:-]+\|/.test(l));
  if (lines.length < 2) return null;
  const rows = lines.map((ln) =>
    ln
      .replace(/^\|/, "")
      .replace(/\|$/, "")
      .split("|")
      .map((cell) => `"${cell.trim().replace(/"/g, '""')}"`)
      .join(",")
  );
  return `"# AI-extracted, please verify"\n${rows.join("\n")}\n`;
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

export const ChatMessageBubble = React.memo(function ChatMessageBubble({
  message,
  onSelectCitation,
  onFeedback,
  onRegenerate,
  onPromoteAttachment,
}: {
  message: ChatMessageItem;
  onSelectCitation: (c: CitationItem) => void;
  onFeedback?: (messageId: string, rating: "up" | "down") => void;
  onRegenerate?: () => void;
  onPromoteAttachment?: (storageKey: string, filename: string) => void;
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
      <div className="flex flex-col items-end gap-1.5">
        <div className="max-w-[85%] sm:max-w-[75%] rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-sm text-primary-foreground shadow-sm">
          {message.content}
        </div>
        {message.attachments && message.attachments.length > 0 && (
          <div className="flex flex-wrap justify-end gap-1.5">
            {message.attachments.map((att) => (
              <div
                key={att.storage_key}
                className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface-subtle px-2.5 py-0.5 text-[11px] text-foreground"
              >
                <Paperclip className="h-3 w-3 text-primary" aria-hidden="true" />
                <span className="max-w-[140px] truncate">{att.filename}</span>
                {onPromoteAttachment && (
                  <button
                    type="button"
                    onClick={() => onPromoteAttachment(att.storage_key, att.filename)}
                    className="font-medium text-primary hover:underline"
                  >
                    Add to knowledge base
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  const missingEvidence = message.content ? isMissingEvidence(message.content) : false;
  const isGeneralKnowledge = message.content
    .trim()
    .toLowerCase()
    .startsWith("general knowledge, not from your documents");
  const csvContent = extractMarkdownTableCsv(message.content);

  const downloadCsvTable = () => {
    let payload = csvContent;
    if (!payload && message.debug_info?.sql_result?.rows?.length) {
      const cols = message.debug_info.sql_result.columns.map((c) => `"${String(c)}"`).join(",");
      const rows = message.debug_info.sql_result.rows.map((r) =>
        r.map((c) => `"${String(c ?? "").replace(/"/g, '""')}"`).join(",")
      );
      payload = `"# AI-extracted, please verify"\n${cols}\n${rows.join("\n")}\n`;
    }
    if (!payload) return;
    const blob = new Blob([payload], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "extracted-table.csv";
    a.click();
    URL.revokeObjectURL(url);
    toast.success("Downloaded table CSV (AI-extracted, please verify)");
  };

  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-2xl border p-4 shadow-sm",
        missingEvidence || isGeneralKnowledge
          ? "border-amber-300/80 bg-amber-50/70 dark:border-amber-800/60 dark:bg-amber-950/25"
          : "border-border/80 bg-card"
      )}
    >
      <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-muted-foreground">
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
        {isGeneralKnowledge && (
          <Badge variant="warning" className="text-[10px]">
            General knowledge, not from your documents
          </Badge>
        )}
        {message.verification_status === "verified" && (
          <Badge variant="success" className="gap-1 text-[10px]">
            <ShieldCheck className="h-3 w-3" aria-hidden="true" />
            Verified
          </Badge>
        )}
        {message.verification_status === "partially_verified" && (
          <Badge variant="warning" className="gap-1 text-[10px]">
            <ShieldAlert className="h-3 w-3" aria-hidden="true" />
            Partially verified
          </Badge>
        )}
        {message.verification_status === "unverified" && !isGeneralKnowledge && (
          <Badge variant="outline" className="text-[10px]">
            Unverified
          </Badge>
        )}
        {typeof (message.searched_docs_count ?? message.debug_info?.searchable_docs_count) ===
          "number" && (
          <span
            data-testid="searched-docs-indicator"
            className="ml-auto text-[10px] text-muted-foreground"
          >
            Searched {message.searched_docs_count ?? message.debug_info?.searchable_docs_count}{" "}
            {(message.searched_docs_count ?? message.debug_info?.searchable_docs_count) === 1
              ? "document"
              : "documents"}
          </span>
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
          {message.citations.map((c, idx) => {
            const srcLabel = c.source_type ? SOURCE_TYPE_LABELS[c.source_type] : undefined;
            return (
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
                {srcLabel && (
                  <span className="rounded bg-primary/10 px-1 py-0.5 text-[10px] font-semibold text-primary">
                    {srcLabel}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {(csvContent || (message.debug_info?.sql_result?.rows?.length ?? 0) > 0) && (
        <div className="flex items-center justify-between rounded-lg border border-border/70 bg-surface-subtle/60 px-2.5 py-1.5 text-[11px]">
          <span className="text-muted-foreground">AI-extracted table detected — please verify</span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-6 gap-1 px-2 text-[11px]"
            onClick={downloadCsvTable}
          >
            <FileSpreadsheet className="h-3 w-3" aria-hidden="true" />
            Download table (CSV)
          </Button>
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
});

export function ChatWorkspace({
  conversationId: rawConversationId,
}: {
  conversationId?: string;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const propConvId = React.useMemo(() => {
    if (rawConversationId && rawConversationId !== "index") return rawConversationId;
    if (pathname && pathname.startsWith("/chat/")) {
      const seg = pathname.slice("/chat/".length).split("/")[0];
      if (seg && seg !== "index") return seg;
    }
    if (typeof window !== "undefined" && window.location.pathname.startsWith("/chat/")) {
      const seg = window.location.pathname.slice("/chat/".length).split("/")[0];
      if (seg && seg !== "index") return seg;
    }
    return undefined;
  }, [rawConversationId, pathname]);

  const [createdConvId, setCreatedConvId] = React.useState<string | undefined>(undefined);
  React.useEffect(() => {
    setCreatedConvId(undefined);
  }, [propConvId]);
  const conversationId = propConvId ?? createdConvId;

  const queryClient = useQueryClient();
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);

  const [messages, setMessages] = React.useState<ChatMessageItem[]>([]);
  const [visibleLimit, setVisibleLimit] = React.useState<number>(40);
  const [input, setInput] = React.useState("");
  const [convSearch, setConvSearch] = React.useState("");
  const [historyOpen, setHistoryOpen] = React.useState(false);
  const [streaming, setStreaming] = React.useState(false);
  const [streamStage, setStreamStage] = React.useState<string>("");
  const [detailMode, setDetailMode] = React.useState<"concise" | "detailed">("concise");
  const [answerMode, setAnswerMode] = React.useState<"ground_only" | "general_knowledge">(
    "ground_only"
  );
  const [pendingAttachments, setPendingAttachments] = React.useState<
    ChatAttachmentUploadResult[]
  >([]);
  const [uploadingAttachment, setUploadingAttachment] = React.useState(false);
  const [selectedDocIds, setSelectedDocIds] = React.useState<string[]>([]);
  const [recentDocIds, setRecentDocIds] = React.useState<string[]>([]);
  const [qrScannerOpen, setQrScannerOpen] = React.useState(false);
  const [llmError, setLlmError] = React.useState<string | null>(null);
  const [activeCitation, setActiveCitation] = React.useState<CitationItem | null>(null);
  const [feedbackModal, setFeedbackModal] = React.useState<{
    messageId: string;
    rating: "up" | "down";
  } | null>(null);
  const [feedbackComment, setFeedbackComment] = React.useState("");
  const [renameTarget, setRenameTarget] = React.useState<ConversationSummary | null>(null);
  const [renameValue, setRenameValue] = React.useState("");
  const attInputRef = React.useRef<HTMLInputElement | null>(null);
  const abortRef = React.useRef<AbortController | null>(null);
  const [viewportHeight, setViewportHeight] = React.useState<number | null>(null);
  const {
    scrollRef,
    contentRef,
    isAtBottom,
    hasNewContent,
    onScroll,
    scrollToBottom,
    resetFollowing,
    notifyContentUpdated,
    captureScrollHeightBeforePrepend,
  } = useStickToBottom();

  React.useEffect(() => {
    if (typeof window === "undefined") return;
    const prevOverflow = document.body.style.overflow;
    const prevOverscroll = document.documentElement.style.overscrollBehaviorY;
    document.body.style.overflow = "hidden";
    document.documentElement.style.overscrollBehaviorY = "contain";

    const updateViewport = () => {
      if (window.visualViewport) {
        setViewportHeight(Math.round(window.visualViewport.height));
      }
    };
    updateViewport();
    window.visualViewport?.addEventListener("resize", updateViewport);
    return () => {
      document.body.style.overflow = prevOverflow;
      document.documentElement.style.overscrollBehaviorY = prevOverscroll;
      window.visualViewport?.removeEventListener("resize", updateViewport);
    };
  }, []);

  React.useEffect(() => {
    try {
      const saved = window.sessionStorage.getItem(`chat_mode_${user?.id || "anon"}`);
      if (saved === "concise" || saved === "detailed") {
        setDetailMode(saved);
      }
      const rawRecent = window.sessionStorage.getItem(
        `chat_recent_docs_${user?.id || "anon"}`
      );
      if (rawRecent) {
        const parsed = JSON.parse(rawRecent);
        if (Array.isArray(parsed)) {
          setRecentDocIds(parsed.filter((x): x is string => typeof x === "string"));
        }
      }
    } catch {
      // ignore storage errors
    }
  }, [user?.id]);

  React.useEffect(() => {
    if (typeof window === "undefined" || conversationId) return;
    const params = new URLSearchParams(window.location.search);
    const docParam = params.get("doc");
    if (docParam) {
      const ids = docParam
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      if (ids.length > 0) setSelectedDocIds(ids);
    }
  }, [conversationId]);

  React.useEffect(() => {
    const onOpenQr = () => setQrScannerOpen(true);
    window.addEventListener("open-qr-scanner", onOpenQr);
    return () => window.removeEventListener("open-qr-scanner", onOpenQr);
  }, []);

  React.useEffect(() => {
    notifyContentUpdated();
  }, [messages, streamStage, notifyContentUpdated]);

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
        items: ScopableDocument[];
      }>("/documents?page_size=100"),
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
    staleTime: 5_000,
    queryFn: () =>
      apiFetch<ConversationDetail>(`/chat/conversations/${conversationId}`),
  });

  React.useEffect(() => {
    setVisibleLimit(40);
  }, [conversationId]);

  React.useEffect(() => {
    if (detailQuery.data) {
      if (Array.isArray(detailQuery.data.messages) && detailQuery.data.messages.length > 0) {
        setMessages(detailQuery.data.messages);
      }
      if (
        detailQuery.data.answer_mode === "ground_only" ||
        detailQuery.data.answer_mode === "general_knowledge"
      ) {
        setAnswerMode(detailQuery.data.answer_mode);
      }
      if (Array.isArray(detailQuery.data.document_ids)) {
        setSelectedDocIds(detailQuery.data.document_ids);
      }
    } else if (!conversationId) {
      setMessages([]);
    }
  }, [detailQuery.data, conversationId]);

  const deleteConv = useMutation({
    mutationFn: (id: string) =>
      apiFetch<{ message: string }>(`/chat/conversations/${id}`, {
        method: "DELETE",
      }),
    onMutate: async (deletedId: string) => {
      await queryClient.cancelQueries({ queryKey: ["conversations"] });
      const prev = queryClient.getQueryData<ConversationSummary[]>(["conversations"]);
      if (prev) {
        queryClient.setQueryData<ConversationSummary[]>(
          ["conversations"],
          prev.filter((c) => c.id !== deletedId)
        );
      }
      return { prev };
    },
    onError: (_err, _deletedId, ctx) => {
      if (ctx?.prev) {
        queryClient.setQueryData(["conversations"], ctx.prev);
      }
      toast.error("Failed to delete conversation");
    },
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
    const nextTitle = renameValue.trim();
    const targetId = renameTarget.id;
    const prevConvs = queryClient.getQueryData<ConversationSummary[]>(["conversations"]);
    if (prevConvs) {
      queryClient.setQueryData<ConversationSummary[]>(
        ["conversations"],
        prevConvs.map((c) => (c.id === targetId ? { ...c, title: nextTitle } : c))
      );
    }
    setRenameTarget(null);
    try {
      await apiFetch(`/chat/conversations/${targetId}`, {
        method: "PATCH",
        body: JSON.stringify({ title: nextTitle }),
      });
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
      toast.success("Conversation renamed");
    } catch {
      if (prevConvs) {
        queryClient.setQueryData(["conversations"], prevConvs);
      }
      toast.error("Rename failed");
    }
  };

  const handleAttachFiles = async (fileList: FileList | File[] | null) => {
    if (!fileList) return;
    const files = Array.from(fileList);
    if (files.length === 0) return;
    const slots = Math.max(0, 3 - pendingAttachments.length);
    if (slots === 0) {
      toast.error("Maximum 3 image attachments per message");
      return;
    }
    const chosen = files.slice(0, slots);
    setUploadingAttachment(true);
    try {
      for (const f of chosen) {
        if (!/\.(png|jpe?g|webp)$/i.test(f.name) && !f.type.startsWith("image/")) {
          toast.error(`${f.name}: only PNG, JPG, or WEBP images are supported`);
          continue;
        }
        if (f.size > 5 * 1024 * 1024) {
          toast.error(`${f.name}: exceeds 5 MB limit`);
          continue;
        }
        const uploaded = await uploadChatAttachmentWithPresignedFallback(f);
        setPendingAttachments((prev) => [...prev, uploaded].slice(0, 3));
      }
    } catch (err) {
      toast.error(err instanceof ApiClientError ? err.message : "Image upload failed");
    } finally {
      setUploadingAttachment(false);
    }
  };

  const handlePromoteAttachment = async (storageKey: string, filename: string) => {
    try {
      await apiFetch("/chat/attachments/promote", {
        method: "POST",
        body: JSON.stringify({
          storage_key: storageKey,
          filename,
          visibility: "private",
        }),
      });
      toast.success(`${filename} added to knowledge base for indexing`);
      queryClient.invalidateQueries({ queryKey: ["chat-docs-status"] });
      queryClient.invalidateQueries({ queryKey: ["documents"] });
    } catch (err) {
      toast.error(err instanceof ApiClientError ? err.message : "Failed to add to knowledge base");
    }
  };

  const sendQuestion = async (questionText: string) => {
    const q = questionText.trim();
    if (!q || streaming) return;

    const attachmentsToSend = pendingAttachments.map((a) => ({
      storage_key: a.storage_key,
      filename: a.filename,
      mime_type: a.mime_type,
    }));
    setInput("");
    setPendingAttachments([]);
    const scopeToSend = [...selectedDocIds];
    if (scopeToSend.length > 0) {
      const mergedRecent = [
        ...scopeToSend,
        ...recentDocIds.filter((id) => !scopeToSend.includes(id)),
      ].slice(0, 8);
      setRecentDocIds(mergedRecent);
      try {
        window.sessionStorage.setItem(
          `chat_recent_docs_${user?.id || "anon"}`,
          JSON.stringify(mergedRecent)
        );
      } catch {
        // ignore storage errors
      }
    }
    const userMsg: ChatMessageItem = {
      id: `temp-u-${Date.now()}`,
      role: "user",
      content: q,
      citations: [],
      attachments: attachmentsToSend,
    };
    const assistantMsgId = `temp-a-${Date.now()}`;
    const assistantPlaceholder: ChatMessageItem = {
      id: assistantMsgId,
      role: "assistant",
      content: "",
      citations: [],
    };
    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    resetFollowing();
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
            answer_mode: answerMode,
            attachments: attachmentsToSend,
            document_ids: scopeToSend,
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
      let pendingTokens = "";
      let flushTimer: number | null = null;
      let flushRaf: number | null = null;

      const flushPendingTokens = () => {
        if (flushTimer !== null) {
          window.clearTimeout(flushTimer);
          flushTimer = null;
        }
        if (flushRaf !== null && typeof window.cancelAnimationFrame === "function") {
          window.cancelAnimationFrame(flushRaf);
          flushRaf = null;
        }
        if (!pendingTokens) return;
        const chunk = pendingTokens;
        pendingTokens = "";
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId ? { ...m, content: m.content + chunk } : m
          )
        );
      };

      const scheduleTokenFlush = () => {
        if (flushTimer !== null || flushRaf !== null) return;
        if (typeof window.requestAnimationFrame === "function") {
          flushRaf = window.requestAnimationFrame(() => {
            flushRaf = null;
            flushPendingTokens();
          });
        } else {
          flushTimer = window.setTimeout(() => {
            flushTimer = null;
            flushPendingTokens();
          }, 50);
        }
      };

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
              pendingTokens += String(payload.token ?? "");
              scheduleTokenFlush();
            } else if (currentEvent === "replace") {
              pendingTokens = "";
              flushPendingTokens();
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId ? { ...m, content: payload.content || "" } : m
                )
              );
            } else if (currentEvent === "citations") {
              flushPendingTokens();
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantMsgId
                    ? { ...m, citations: payload.citations || [] }
                    : m
                )
              );
            } else if (currentEvent === "done") {
              flushPendingTokens();
              setLlmError(null);
              let snapshotMessages: ChatMessageItem[] = [];
              setMessages((prev) => {
                const next = prev.map((m) =>
                  m.id === assistantMsgId
                    ? {
                        ...m,
                        id: payload.message_id,
                        model_name: payload.model_name,
                        verification_status: payload.verification_status,
                        answer_mode: payload.answer_mode,
                        searched_docs_count:
                          typeof payload.searched_docs_count === "number"
                            ? payload.searched_docs_count
                            : m.searched_docs_count,
                        debug_info: payload.debug_info,
                      }
                    : m
                );
                snapshotMessages = next;
                if (!conversationId && payload.conversation_id) {
                  queryClient.setQueryData<ConversationDetail>(
                    ["conversation", String(payload.conversation_id)],
                    {
                      id: String(payload.conversation_id),
                      title: q.slice(0, 80),
                      created_at: new Date().toISOString(),
                      updated_at: new Date().toISOString(),
                      answer_mode: answerMode,
                      document_ids: scopeToSend,
                      messages: snapshotMessages,
                    }
                  );
                }
                return next;
              });
              queryClient.invalidateQueries({ queryKey: ["conversations"] });
              if (!conversationId && payload.conversation_id) {
                const newId = String(payload.conversation_id);
                setCreatedConvId(newId);
                if (typeof window !== "undefined") {
                  window.history.replaceState(null, "", `/chat/${newId}`);
                }
              }
            } else if (currentEvent === "error") {
              flushPendingTokens();
              const msg = payload.message || "Chat error";
              setLlmError(msg);
              toast.error(msg);
            }
          }
        }
      }
      flushPendingTokens();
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
    const list = Array.isArray(convsQuery.data) ? convsQuery.data : [];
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
          setCreatedConvId(undefined);
          setMessages([]);
          if (typeof window !== "undefined" && window.location.pathname !== "/chat") {
            window.history.replaceState(null, "", "/chat");
          }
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
        <div
          style={viewportHeight ? { height: `${Math.max(340, viewportHeight - 172)}px` } : undefined}
          className="flex h-[calc(100dvh-11rem)] min-h-[360px] gap-4 md:h-[calc(100dvh-8.5rem)] lg:h-[calc(100dvh-6.5rem)]"
        >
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
            className="relative flex min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-border/80 bg-card shadow-sm"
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
                <div
                  className="hidden sm:inline-flex items-center rounded-lg border border-border bg-surface-subtle p-0.5 text-[11px]"
                  title="Documents only enforces strict cited answers; Documents + general knowledge clearly labels outside knowledge without inventing citations."
                >
                  <button
                    type="button"
                    onClick={() => setAnswerMode("ground_only")}
                    className={cn(
                      "rounded-md px-2 py-0.5 font-medium transition-colors",
                      answerMode === "ground_only"
                        ? "bg-card text-foreground shadow-sm"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Documents only
                  </button>
                  <button
                    type="button"
                    onClick={() => setAnswerMode("general_knowledge")}
                    className={cn(
                      "rounded-md px-2 py-0.5 font-medium transition-colors",
                      answerMode === "general_knowledge"
                        ? "bg-amber-500/20 text-amber-800 dark:text-amber-200 shadow-sm"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    Documents + general knowledge
                  </button>
                </div>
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
              data-testid="chat-message-list"
              onScroll={onScroll}
              className="flex-1 min-h-0 overflow-y-auto overscroll-y-contain [overflow-anchor:auto] p-4 sm:p-5"
            >
              <div ref={contentRef} className="space-y-4">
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
                <>
                  {messages.length > visibleLimit && (
                    <div className="flex justify-center pb-2">
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          captureScrollHeightBeforePrepend();
                          setVisibleLimit((prev) => prev + 40);
                        }}
                      >
                        Show earlier messages ({messages.length - visibleLimit} hidden)
                      </Button>
                    </div>
                  )}
                  {(messages.length > visibleLimit
                    ? messages.slice(messages.length - visibleLimit)
                    : messages
                  ).map((m, idx, visibleArr) => (
                    <ChatMessageBubble
                      key={m.id}
                      message={m}
                      onSelectCitation={(c) => setActiveCitation(c)}
                      onPromoteAttachment={handlePromoteAttachment}
                      onFeedback={(messageId, rating) =>
                        setFeedbackModal({ messageId, rating })
                      }
                      onRegenerate={
                        m.role === "assistant" && idx === visibleArr.length - 1
                          ? handleRegenerate
                          : undefined
                      }
                    />
                  ))}
                </>
              )}
              </div>
            </div>

            {!isAtBottom && messages.length > 0 && (
              <div className="pointer-events-none flex justify-center px-3 pb-2 -mt-9 relative z-10">
                <button
                  type="button"
                  data-testid="jump-to-latest"
                  onClick={() => scrollToBottom("smooth")}
                  className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-border bg-card/95 px-3 py-1.5 text-xs font-medium text-foreground shadow-lg backdrop-blur transition-transform hover:scale-[1.02] hover:bg-accent"
                >
                  <ArrowDown className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                  <span>Jump to latest</span>
                  {hasNewContent && (
                    <span
                      className="h-2 w-2 rounded-full bg-primary animate-pulse"
                      aria-label="New streamed content"
                    />
                  )}
                </button>
              </div>
            )}

            {streaming && streamStage && (
              <div className="flex items-center gap-2 border-t border-border/60 bg-surface-subtle/60 px-4 py-1.5 text-xs text-muted-foreground">
                <span className="h-2 w-2 rounded-full bg-primary animate-pulse" aria-hidden="true" />
                <span className="capitalize">{streamStage}...</span>
              </div>
            )}

            {pendingAttachments.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 border-t border-border/60 bg-surface-subtle/50 px-3 py-2 text-xs">
                {pendingAttachments.map((att) => (
                  <div
                    key={att.storage_key}
                    className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-2.5 py-1"
                  >
                    <Paperclip className="h-3 w-3 text-primary" aria-hidden="true" />
                    <span className="max-w-[140px] truncate font-medium">{att.filename}</span>
                    <button
                      type="button"
                      onClick={() => handlePromoteAttachment(att.storage_key, att.filename)}
                      className="text-[11px] font-medium text-primary hover:underline"
                      title="Add this image to your indexed knowledge base"
                    >
                      Add to KB
                    </button>
                    <button
                      type="button"
                      aria-label={`Remove ${att.filename}`}
                      onClick={() =>
                        setPendingAttachments((prev) =>
                          prev.filter((p) => p.storage_key !== att.storage_key)
                        )
                      }
                      className="rounded-full p-0.5 text-muted-foreground hover:text-destructive"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            <DocumentScopeChips
              documents={docsStatusQuery.data?.items ?? []}
              selectedIds={selectedDocIds}
              onRemove={(id) =>
                setSelectedDocIds((prev) => prev.filter((x) => x !== id))
              }
              onClearAll={() => setSelectedDocIds([])}
            />

            <form
              onSubmit={(e) => {
                e.preventDefault();
                sendQuestion(input);
              }}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                if (e.dataTransfer.files?.length) {
                  e.preventDefault();
                  handleAttachFiles(e.dataTransfer.files);
                }
              }}
              className="flex flex-wrap items-center gap-2 border-t border-border/80 bg-card p-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]"
            >
              <input
                ref={attInputRef}
                type="file"
                multiple
                accept=".png,.jpg,.jpeg,.webp"
                aria-label="Attach image files"
                className="sr-only"
                onChange={(e) => {
                  handleAttachFiles(e.target.files);
                  e.currentTarget.value = "";
                }}
              />
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                className="shrink-0"
                disabled={streaming || uploadingAttachment || pendingAttachments.length >= 3}
                onClick={() => attInputRef.current?.click()}
                aria-label="Attach image"
                title="Attach up to 3 images (5 MB max each)"
              >
                <Paperclip className="h-4 w-4" />
              </Button>
              <Button
                type="button"
                variant="outline"
                size="icon-sm"
                className="shrink-0"
                disabled={streaming}
                onClick={() => setQrScannerOpen(true)}
                aria-label="Scan QR code"
                title="Scan a QR code from camera or image"
                data-testid="chat-scan-qr"
              >
                <QrCode className="h-4 w-4" />
              </Button>
              <DocumentScopeSelector
                documents={docsStatusQuery.data?.items ?? []}
                selectedIds={selectedDocIds}
                recentIds={recentDocIds}
                onChange={setSelectedDocIds}
                disabled={streaming}
              />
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
                placeholder={
                  answerMode === "general_knowledge"
                    ? "Ask using documents + general knowledge..."
                    : "Ask a question about your documents..."
                }
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onPaste={(e) => {
                  const files = Array.from(e.clipboardData.files || []);
                  if (files.some((f) => f.type.startsWith("image/"))) {
                    e.preventDefault();
                    handleAttachFiles(files);
                  }
                }}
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
              ? `Page ${activeCitation.page} · Score ${activeCitation.score}${
                  activeCitation.source_type ? ` · ${activeCitation.source_type}` : ""
                }`
              : undefined
          }
          className="max-w-lg"
        >
          {activeCitation && (
            <div className="flex h-full flex-col gap-3">
              <div className="max-h-32 overflow-y-auto rounded-lg border border-border bg-surface-subtle p-3 text-xs text-foreground leading-relaxed">
                {activeCitation.caption && (
                  <p className="mb-1 font-medium text-primary">{activeCitation.caption}</p>
                )}
                {activeCitation.snippet}
              </div>
              {activeCitation.source_type === "attachment" ? (
                <div className="rounded-lg border border-border bg-surface-subtle/60 p-4 text-xs text-muted-foreground space-y-2">
                  <p className="font-medium text-foreground">Chat Attachment Evidence</p>
                  <p>
                    This snippet was extracted directly from your attached image (
                    {activeCitation.filename}). You can promote it to your indexed knowledge base
                    under the message above.
                  </p>
                </div>
              ) : (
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
                    highlightBbox={activeCitation.bbox}
                    sourceType={activeCitation.source_type}
                    extractedPages={citationDocQuery.data?.extracted_pages || []}
                  />
                </div>
              )}
            </div>
          )}
        </Drawer>

        <QrScannerDialog
          open={qrScannerOpen}
          onClose={() => setQrScannerOpen(false)}
          onAskAbout={(qrPayload) => {
            setQrScannerOpen(false);
            setInput((prev) =>
              prev ? `${prev}\n${qrPayload}` : `Explain this QR code payload: ${qrPayload}`
            );
          }}
        />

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
