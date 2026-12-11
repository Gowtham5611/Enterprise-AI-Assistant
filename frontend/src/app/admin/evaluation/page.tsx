"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Play, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { LazyBarChart } from "@/components/charts/lazy-bar-chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { TableSkeleton } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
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
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "Evaluation" }]}
            title="Evaluation & Model Versions"
            description="RAGAS faithfulness/relevancy metrics and retrieval fine-tuning lifecycle."
            actions={
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => runEval.mutate()}
                  loading={runEval.isPending}
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  Run RAGAS Eval
                </Button>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => runTrain.mutate()}
                  loading={runTrain.isPending}
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  Run Training Pipeline
                </Button>
              </div>
            }
          />

          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 py-4 text-xs">
              {runtimeQuery.data?.active_models ? (
                <>
                  <div className="flex flex-wrap items-center gap-3">
                    <span>
                      <strong>LLM:</strong>{" "}
                      <span className="font-mono">
                        {runtimeQuery.data.active_models.llm_provider} /{" "}
                        {runtimeQuery.data.active_models.llm_model}
                      </span>
                    </span>
                    <StatusChip
                      status={
                        runtimeQuery.data.active_models.llm_available ? "active" : "failed"
                      }
                      label={
                        runtimeQuery.data.active_models.llm_available
                          ? "Active"
                          : "Unavailable"
                      }
                    />
                    <span>
                      <strong>Embeddings:</strong>{" "}
                      <span className="font-mono">
                        {runtimeQuery.data.active_models.embedding_model}
                      </span>
                    </span>
                    <span>
                      <strong>Reranker:</strong>{" "}
                      <span className="font-mono">
                        {runtimeQuery.data.active_models.reranker_model}
                      </span>
                    </span>
                  </div>
                  {!runtimeQuery.data.active_models.llm_available && (
                    <span className="text-destructive font-medium">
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
              <CardTitle>RAGAS &amp; Retrieval Metrics</CardTitle>
              <CardDescription>Trend across recent golden-set benchmark runs</CardDescription>
            </CardHeader>
            <CardContent>
              {chartData.length === 0 ? (
                <EmptyState
                  icon={Activity}
                  title="No evaluation runs recorded"
                  description="Run RAGAS Eval to populate quality and retrieval metrics."
                />
              ) : (
                <LazyBarChart
                  data={chartData}
                  xKey="run"
                  showLegend
                  yDomain={[0, 1]}
                  series={[
                    { dataKey: "faithfulness", name: "Faithfulness", color: "#2563eb" },
                    { dataKey: "relevancy", name: "Relevancy", color: "#10b981" },
                    { dataKey: "recall_at_5", name: "Recall@5", color: "#f59e0b" },
                    { dataKey: "ndcg_at_10", name: "nDCG@10", color: "#6366f1" },
                  ]}
                />
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Evaluation History</CardTitle>
            </CardHeader>
            <CardContent>
              {evalsQuery.isLoading ? (
                <TableSkeleton rows={4} cols={7} />
              ) : (evalsQuery.data ?? []).length === 0 ? (
                <EmptyState
                  icon={Activity}
                  title="No evaluation history"
                  description="Benchmark runs appear here after execution."
                />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Dataset</TableHead>
                      <TableHead>Faithfulness</TableHead>
                      <TableHead>Relevancy</TableHead>
                      <TableHead>Recall@5</TableHead>
                      <TableHead>MRR@10</TableHead>
                      <TableHead>nDCG@10</TableHead>
                      <TableHead>Status</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(evalsQuery.data ?? []).map((e) => (
                      <TableRow key={e.id}>
                        <TableCell className="font-medium">{e.dataset_name}</TableCell>
                        <TableCell className="font-mono text-xs">{e.faithfulness.toFixed(3)}</TableCell>
                        <TableCell className="font-mono text-xs">{e.answer_relevancy.toFixed(3)}</TableCell>
                        <TableCell className="font-mono text-xs">{e.retrieval_recall_at_5.toFixed(3)}</TableCell>
                        <TableCell className="font-mono text-xs">{e.retrieval_mrr_at_10.toFixed(3)}</TableCell>
                        <TableCell className="font-mono text-xs">{e.retrieval_ndcg_at_10.toFixed(3)}</TableCell>
                        <TableCell>
                          <StatusChip
                            status={e.passed ? "ok" : "failed"}
                            label={e.passed ? "Passed" : "Failed"}
                          />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Model Versions</CardTitle>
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
                    className="flex items-center justify-between rounded-lg border border-border p-3 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-foreground">
                        {m.name} ({m.kind})
                      </p>
                      <p className="font-mono text-muted-foreground">Base: {m.base_model}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      {m.is_active ? (
                        <Badge variant="success">Active</Badge>
                      ) : (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => activateModel.mutate(m.id)}
                        >
                          <RotateCcw className="h-3 w-3" aria-hidden="true" />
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
