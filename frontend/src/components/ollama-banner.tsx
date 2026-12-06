"use client";

import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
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
    <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-amber-500/10 px-4 py-1.5 text-xs text-amber-900 dark:text-amber-200">
      <div className="flex items-center gap-2">
        {isDev && (
          <span className="rounded bg-amber-500/20 px-1.5 py-0.5 font-semibold tracking-wide">
            DEV MODE
          </span>
        )}
        {isPulling && (
          <>
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            <span>
              Local LLM model <strong>{llm?.model}</strong> is downloading in Ollama.
            </span>
          </>
        )}
        {isLlmDown && (
          <span className="text-destructive font-medium">
            LLM unavailable: {llm?.detail || "Configure GEMINI_API_KEY or start Ollama."}
          </span>
        )}
        {isDev && !isPulling && !isLlmDown && (
          <span>SQLite + local persistent Qdrant + in-process worker</span>
        )}
      </div>
      {llm?.model && !isLlmDown && (
        <span className="text-[11px] opacity-80">
          LLM: {llm.provider} / {llm.model}
        </span>
      )}
    </div>
  );
}
