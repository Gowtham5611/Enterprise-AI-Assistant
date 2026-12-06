"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, RotateCcw } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";

interface EvalItem {
  id: string;
  dataset_name: string;
  faithfulness: number;
  answer_relevancy: number;
  context_precision: number;
  context_recall: number;
  retrieval_recall_at_5: number;
  retrieval_mrr_at_10: number;
  retrieval_ndcg_at_10: number;
  passed: boolean;
  created_at: string;
}

interface ModelItem {
  id: string;
  name: string;
  kind: string;
  base_model: string;
  is_active: boolean;
  metrics: Record<string, number>;
  created_at: string;
}

export default function AdminEvaluationPage() {
  const queryClient = useQueryClient();

  const evalsQuery = useQuery({
    queryKey: ["admin-evals"],
    queryFn: () => apiFetch<EvalItem[]>("/admin/evals"),
  });

  const modelsQuery = useQuery({
    queryKey: ["admin-models"],
    queryFn: () => apiFetch<ModelItem[]>("/admin/models"),
  });

  const runtimeQuery = useQuery({
    queryKey: ["admin-settings-runtime"],
    queryFn: () =>
      apiFetch<{
        active_models?: {
          llm_provider: string;
          llm_model: string;
          llm_available: boolean;
          llm_detail: string;
          embedding_model: string;
          reranker_model: string;
          allow_local_fallbacks: boolean;
        };
      }>("/admin/settings"),
  });

  const runEval = useMutation({
    mutationFn: () => apiFetch("/admin/evals/run", { method: "POST" }),
    onSuccess: () => {
      toast.success("RAGAS evaluation queued");
      queryClient.invalidateQueries({ queryKey: ["admin-evals"] });
    },
  });

  const runTrain = useMutation({
    mutationFn: () => apiFetch("/admin/models/train", { method: "POST" }),
    onSuccess: () => {
      toast.success("Retrieval training pipeline queued");
    },
  });

  const activateModel = useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/admin/models/${id}/activate`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Active model version updated");
      queryClient.invalidateQueries({ queryKey: ["admin-models"] });
    },
  });

  const chartData = (evalsQuery.data ?? [])
    .slice(0, 10)
    .reverse()
    .map((e, i) => ({
      run: `#${i + 1}`,
      faithfulness: e.faithfulness,
      relevancy: e.answer_relevancy,
      recall_at_5: e.retrieval_recall_at_5,
      ndcg_at_10: e.retrieval_ndcg_at_10,
    }));

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold tracking-tight">
                Evaluation &amp; Model Versions
              </h1>
              <p className="text-sm text-muted-foreground">
                RAGAS faithfulness/relevancy metrics and retrieval fine-tuning lifecycle
              </p>
            </div>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => runEval.mutate()}
                disabled={runEval.isPending}
              >
                <Play className="mr-1.5 h-3.5 w-3.5" />
                Run RAGAS Eval
              </Button>
              <Button
                size="sm"
                onClick={() => runTrain.mutate()}
                disabled={runTrain.isPending}
              >
                <Play className="mr-1.5 h-3.5 w-3.5" />
                Run Training Pipeline
              </Button>
            </div>
          </div>

          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 py-3 text-xs">
              {runtimeQuery.data?.active_models ? (
                <>
                  <div className="flex flex-wrap items-center gap-3">
                    <span>
                      <strong>LLM:</strong>{" "}
                      {runtimeQuery.data.active_models.llm_provider} /{" "}
                      {runtimeQuery.data.active_models.llm_model}
                    </span>
                    <Badge
                      variant={
                        runtimeQuery.data.active_models.llm_available
                          ? "default"
                          : "destructive"
                      }
                    >
                      {runtimeQuery.data.active_models.llm_available
                        ? "Active"
                        : "Unavailable"}
                    </Badge>
                    <span>
                      <strong>Embeddings:</strong>{" "}
                      {runtimeQuery.data.active_models.embedding_model}
                    </span>
                    <span>
                      <strong>Reranker:</strong>{" "}
                      {runtimeQuery.data.active_models.reranker_model}
                    </span>
                  </div>
                  {!runtimeQuery.data.active_models.llm_available && (
                    <span className="text-destructive">
                      {runtimeQuery.data.active_models.llm_detail}
                    </span>
                  )}
                </>
              ) : (
                <span className="text-muted-foreground">
                  Loading active runtime model status...
                </span>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">RAGAS &amp; Retrieval Metrics</CardTitle>
            </CardHeader>
            <CardContent className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="run" fontSize={12} />
                  <YAxis domain={[0, 1]} fontSize={12} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="faithfulness" fill="#2563eb" />
                  <Bar dataKey="relevancy" fill="#10b981" />
                  <Bar dataKey="recall_at_5" fill="#f59e0b" />
                  <Bar dataKey="ndcg_at_10" fill="#8b5cf6" />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Evaluation History</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b uppercase text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-4">Dataset</th>
                    <th className="py-2 pr-4">Faithfulness</th>
                    <th className="py-2 pr-4">Relevancy</th>
                    <th className="py-2 pr-4">Recall@5</th>
                    <th className="py-2 pr-4">MRR@10</th>
                    <th className="py-2 pr-4">nDCG@10</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {(evalsQuery.data ?? []).map((e) => (
                    <tr key={e.id}>
                      <td className="py-2.5 pr-4 font-medium">{e.dataset_name}</td>
                      <td className="py-2.5 pr-4">{e.faithfulness.toFixed(3)}</td>
                      <td className="py-2.5 pr-4">{e.answer_relevancy.toFixed(3)}</td>
                      <td className="py-2.5 pr-4">{e.retrieval_recall_at_5.toFixed(3)}</td>
                      <td className="py-2.5 pr-4">{e.retrieval_mrr_at_10.toFixed(3)}</td>
                      <td className="py-2.5 pr-4">{e.retrieval_ndcg_at_10.toFixed(3)}</td>
                      <td className="py-2.5">
                        <Badge variant={e.passed ? "success" : "destructive"}>
                          {e.passed ? "Passed" : "Failed"}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Model Versions</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {(modelsQuery.data ?? []).length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  Using base model (BAAI/bge-small-en-v1.5). Run training to register fine-tuned versions.
                </p>
              ) : (
                modelsQuery.data?.map((m) => (
                  <div
                    key={m.id}
                    className="flex items-center justify-between rounded border p-3 text-xs"
                  >
                    <div>
                      <p className="font-semibold">
                        {m.name} ({m.kind})
                      </p>
                      <p className="text-muted-foreground">Base: {m.base_model}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      {m.is_active ? (
                        <Badge variant="success">Active</Badge>
                      ) : (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => activateModel.mutate(m.id)}
                        >
                          <RotateCcw className="mr-1 h-3 w-3" />
                          Activate
                        </Button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </AppShell>
    </AuthGuard>
  );
}
