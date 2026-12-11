"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { GitFork, Search } from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { AuthGuard } from "@/components/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { CardSkeleton } from "@/components/ui/skeleton";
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
      e.source.toLowerCase().includes(filter.toLowerCase()) ||
      e.target.toLowerCase().includes(filter.toLowerCase()) ||
      e.relation.toLowerCase().includes(filter.toLowerCase())
  );

  return (
    <AuthGuard allowedRoles={["admin"]}>
      <AppShell>
        <div className="space-y-6">
          <PageHeader
            breadcrumbs={[{ label: "Administration" }, { label: "Knowledge Graph" }]}
            title="Knowledge Graph"
            description="Permission-filtered entities, verified relations, and document evidence quotes."
            actions={
              <div className="relative w-full sm:w-72">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  aria-label="Filter entities or relations"
                  className="h-9 pl-9 text-xs"
                  placeholder="Filter entities or relations..."
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                />
              </div>
            }
          />

          {graphQuery.isLoading ? (
            <div className="grid gap-4 md:grid-cols-3">
              <CardSkeleton lines={4} />
              <div className="md:col-span-2">
                <CardSkeleton lines={4} />
              </div>
            </div>
          ) : (
            <div className="grid gap-4 md:grid-cols-3">
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm">Entities ({nodes.length})</CardTitle>
                </CardHeader>
                <CardContent className="max-h-96 overflow-y-auto space-y-1.5 text-xs">
                  {nodes.length === 0 ? (
                    <EmptyState
                      icon={GitFork}
                      title="No entities"
                      description="Indexed documents will populate graph entities."
                    />
                  ) : (
                    nodes.map((n) => (
                      <div
                        key={n.id}
                        className="flex items-center justify-between gap-2 rounded-lg border border-border/70 px-2.5 py-1.5"
                      >
                        <span className="font-medium truncate">{n.label}</span>
                        <Badge variant="outline" className="text-[10px] shrink-0">
                          {n.type}
                        </Badge>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>

              <Card className="md:col-span-2">
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm">Verified Relations ({edges.length})</CardTitle>
                  <CardDescription>Click a relation to inspect its source quote</CardDescription>
                </CardHeader>
                <CardContent className="max-h-96 overflow-y-auto space-y-2 text-xs">
                  {edges.length === 0 ? (
                    <EmptyState
                      icon={GitFork}
                      title="No relations found"
                      description="Try clearing the filter or indexing more documents."
                    />
                  ) : (
                    edges.map((e, i) => (
                      <button
                        key={i}
                        type="button"
                        onClick={() => setSelectedEdge(e)}
                        className="w-full rounded-lg border border-border/80 bg-surface-subtle/40 p-2.5 text-left transition-colors hover:border-primary/40 hover:bg-accent"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span>
                            <strong>{e.source}</strong>{" "}
                            <span className="font-mono text-primary">--[{e.relation}]--&gt;</span>{" "}
                            <strong>{e.target}</strong>
                          </span>
                          <span className="font-mono text-muted-foreground">
                            {e.filename}, p.{e.page}
                          </span>
                        </div>
                      </button>
                    ))
                  )}
                </CardContent>
              </Card>
            </div>
          )}

          {selectedEdge && (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm">
                  Relation Evidence: {selectedEdge.source} --[{selectedEdge.relation}]--&gt;{" "}
                  {selectedEdge.target}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs space-y-2">
                <p>
                  <strong>Source:</strong> {selectedEdge.filename}, Page {selectedEdge.page}
                </p>
                <p className="rounded-lg border border-border bg-surface-subtle p-3 italic leading-relaxed">
                  &ldquo;{selectedEdge.quote}&rdquo;
                </p>
              </CardContent>
            </Card>
          )}
        </div>
      </AppShell>
    </AuthGuard>
  );
}
