"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertCircle, Loader2, Terminal } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface DeepHealthResponse {
  status: string;
  dev_mode?: boolean;
  checks?: {
    llm?: {
      status: string;
      provider?: string;
      model?: string;
      detail?: string;
    };
  };
}

export function OllamaStatusBanner() {
  const { data } = useQuery({
    queryKey: ["health-deep-banner"],
    queryFn: () => apiFetch<DeepHealthResponse>("/health/deep"),
    refetchInterval: (q) =>
      q.state.data?.checks?.llm?.status === "pulling" ? 10_000 : false,
    retry: false,
  });

  const llm = data?.checks?.llm;
  const isDev = Boolean(data?.dev_mode);
  const isPulling = llm?.status === "pulling";
  const isLlmDown = llm?.status === "error";

  if (!isDev && !isPulling && !isLlmDown) {
    return null;
  }

  return (
    <div
      role="status"
      aria-label="Environment status"
      className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-300/80 bg-amber-50 px-4 py-1.5 text-xs text-amber-950 dark:border-amber-800/70 dark:bg-amber-950/50 dark:text-amber-100"
    >
      <div className="flex flex-wrap items-center gap-2">
        {isDev && (
          <span className="inline-flex items-center gap-1 rounded-md border border-amber-400/70 bg-amber-100 px-2 py-0.5 text-[11px] font-semibold tracking-wide text-amber-950 dark:border-amber-700 dark:bg-amber-900/70 dark:text-amber-100">
            <Terminal className="h-3 w-3" aria-hidden="true" />
            DEV MODE
          </span>
        )}
        {isPulling && (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            <span>
              Local LLM model <strong>{llm?.model}</strong> is downloading in Ollama.
            </span>
          </>
        )}
        {isLlmDown && (
          <span className="inline-flex items-center gap-1.5 font-medium text-red-800 dark:text-red-200">
            <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
            LLM unavailable: {llm?.detail || "Configure GEMINI_API_KEY or start Ollama."}
          </span>
        )}
        {isDev && !isPulling && !isLlmDown && (
          <span className="text-amber-950 dark:text-amber-100">
            SQLite + local persistent Qdrant + in-process worker
          </span>
        )}
      </div>
      {llm?.model && !isLlmDown && (
        <span className="font-mono text-[11px] text-amber-950 dark:text-amber-100">
          {llm.provider} / {llm.model}
        </span>
      )}
    </div>
  );
}
