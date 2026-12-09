"use client";

import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { ApiRequestError } from "@/lib/api";
import { getMemoryGraph, type MemoryGraphRecord } from "@/lib/memory";

export default function MemoryGraphPanel({ refreshKey }: { refreshKey?: number }) {
  const [graph, setGraph] = useState<MemoryGraphRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setGraph(await getMemoryGraph(200));
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Failed to load knowledge graph");
      setGraph(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const labelById = new Map((graph?.nodes ?? []).map((node) => [node.id, node.label]));

  return (
    <Card>
      <CardHeader
        title="Knowledge graph"
        description="Your memories and how they relate (latest 200). Sensitive content stays redacted."
      />
      <CardBody className="space-y-4">
        <div className="flex items-center gap-2">
          <Button size="sm" variant="ghost" onClick={() => void load()} disabled={loading}>
            {loading ? "Loading…" : "Refresh graph"}
          </Button>
          {graph?.truncated ? <Badge tone="warn">showing latest 200</Badge> : null}
        </div>
        {error ? (
          <div className="rounded-lg border border-danger-soft bg-danger-soft p-3 text-sm text-danger">{error}</div>
        ) : null}
        {graph && graph.nodes.length === 0 ? (
          <p className="text-sm text-muted">
            No memories yet. Import statements above or add memories to build your knowledge graph.
          </p>
        ) : null}
        {graph && graph.nodes.length > 0 ? (
          <>
            <ul className="space-y-1.5">
              {graph.nodes.map((node) => (
                <li key={node.id} className="flex items-start gap-2 text-sm">
                  <Badge tone="neutral">{node.category}</Badge>
                  <span className="text-muted">{node.label}</span>
                  <Badge tone={node.verification_status === "confirmed" ? "ok" : "neutral"}>
                    {node.verification_status}
                  </Badge>
                </li>
              ))}
            </ul>
            {graph.edges.length > 0 ? (
              <div className="border-t border-line pt-3">
                <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Relationships</h4>
                <ul className="space-y-1.5 text-sm">
                  {graph.edges.map((edge, index) => (
                    <li key={`${edge.source}-${edge.target}-${edge.relation}-${index}`} className="text-muted">
                      <span className="text-foreground">{labelById.get(edge.source) ?? edge.source}</span>
                      {" — "}
                      <Badge tone="neutral">{edge.relation}</Badge>
                      {" — "}
                      <span className="text-foreground">{labelById.get(edge.target) ?? edge.target}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <p className="text-xs text-muted">No relationships linked yet — links between memories appear here.</p>
            )}
          </>
        ) : null}
      </CardBody>
    </Card>
  );
}
