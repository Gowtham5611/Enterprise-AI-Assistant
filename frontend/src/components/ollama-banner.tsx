"use client";

import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface DeepHealthResponse {
  status: string;
  checks?: {
    llm?: {
      status: string;
      provider?: string;
      model?: string;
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
  if (!llm || llm.status !== "pulling") {
    return null;
  }

  return (
    <div className="flex items-center gap-2 border-b bg-amber-500/10 px-4 py-2 text-xs text-amber-800 dark:text-amber-200">
      <Loader2 className="h-3.5 w-3.5 animate-spin" />
      <span>
        Local LLM model <strong>{llm.model}</strong> is downloading in Ollama. Chat
        answers will be available once the pull completes.
      </span>
    </div>
  );
}
