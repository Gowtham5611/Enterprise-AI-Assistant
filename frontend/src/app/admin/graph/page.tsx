"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";

interface GraphNode {
  id: string;
  label: string;
  type: string;
  document_ids: string[];
}

interface GraphEdge {
  source: string;
  target: string;
  relation: string;
  document_id: string;
  filename: string;
  page: number;
  quote: string;
}

interface GraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
  communities: Array<{ id: number; members: string[]; size: number }>;
}

export default function AdminGraphPage() {
  const [filter, setFilter] = React.useState("");
  const [selectedEdge, setSelectedEdge] = React.useState<GraphEdge | null>(null);

  const graphQuery = useQuery({
    queryKey: ["admin-graph"],
    queryFn: () => apiFetch<GraphResponse>("/admin/graph"),
  });

  const nodes = (graphQuery.data?.nodes ?? []).filter(
    (n) =>
      !filter ||
      n.label.toLowerCase().includes(filter.toLowerCase()) ||
      n.type.toLowerCase().includes(filter.toLowerCase())
  );
  const edges = (graphQuery.data?.edges ?? []).filter(
    (e) =>
      !filter ||
      e.source.includes(filter.toLowerCase()) ||
      e.target.includes(filter.toLowerCase()) ||
      e.relation.includes(filter.toLowerCase())
  );

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-2xl font-bold tracking-tight">Knowledge Graph</h1>
              <p className="text-sm text-muted-foreground">
                Permission-filtered entities, verified relations, and communities across documents
              </p>
            </div>
            <Input
              className="max-w-xs"
              placeholder="Filter entities or relations..."
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">Entities ({nodes.length})</CardTitle>
              </CardHeader>
              <CardContent className="max-h-96 overflow-y-auto space-y-1.5 text-xs">
                {nodes.map((n) => (
                  <div
                    key={n.id}
                    className="flex items-center justify-between rounded border px-2 py-1"
                  >
                    <span className="font-medium truncate pr-2">{n.label}</span>
                    <Badge variant="outline" className="text-[10px]">
                      {n.type}
                    </Badge>
                  </div>
                ))}
                {nodes.length === 0 && (
                  <p className="text-muted-foreground">No entities extracted yet.</p>
                )}
              </CardContent>
            </Card>

            <Card className="md:col-span-2">
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">
                  Verified Relations ({edges.length})
                </CardTitle>
              </CardHeader>
              <CardContent className="max-h-96 overflow-y-auto space-y-2 text-xs">
                {edges.map((e, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setSelectedEdge(e)}
                    className="w-full rounded border p-2 text-left hover:bg-accent"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span>
                        <strong>{e.source}</strong>{" "}
                        <span className="text-primary">--[{e.relation}]--&gt;</span>{" "}
                        <strong>{e.target}</strong>
                      </span>
                      <span className="text-muted-foreground">
                        {e.filename}, p.{e.page}
                      </span>
                    </div>
                  </button>
                ))}
                {edges.length === 0 && (
                  <p className="text-muted-foreground">No relations found.</p>
                )}
              </CardContent>
            </Card>
          </div>

          {selectedEdge && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">
                  Relation Evidence: {selectedEdge.source} --[{selectedEdge.relation}]--&gt;{" "}
                  {selectedEdge.target}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs space-y-1">
                <p>
                  <strong>Source:</strong> {selectedEdge.filename}, Page {selectedEdge.page}
                </p>
                <p className="rounded bg-muted p-2 italic">&ldquo;{selectedEdge.quote}&rdquo;</p>
              </CardContent>
            </Card>
          )}
        </div>
      </AppShell>
    </AuthGuard>
  );
}
