"use client";

import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";

export function ReportView({ title, path, params }: { title: string; path: string; params?: Record<string, string> }) {
  const [data, setData] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const qs = params ? `?${new URLSearchParams(params).toString()}` : "";
      setData(await apiFetch<unknown>(`${path}${qs}`));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load report.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [path]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Card className="min-w-0">
      <CardHeader title={title} action={<Button variant="secondary" size="sm" onClick={() => void load()}>Refresh</Button>} />
      <CardBody>
        {loading ? <p className="text-sm text-muted">Loading…</p> : null}
        {error ? <p className="text-xs text-danger" role="alert">{error}</p> : null}
        {!loading && !error ? <ReportData data={data} /> : null}
      </CardBody>
    </Card>
  );
}

function scalarEntries(data: Record<string, unknown>): [string, string][] {
  const entries: [string, string][] = [];
  for (const [key, value] of Object.entries(data)) {
    if (value === null) entries.push([key, "—"]);
    else if (typeof value !== "object") entries.push([key, String(value)]);
  }
  return entries.slice(0, 24);
}

function ReportData({ data }: { data: unknown }) {
  if (data === null || data === undefined) return <p className="text-sm text-muted">No data recorded.</p>;
  if (Array.isArray(data)) {
    if (data.length === 0) return <p className="text-sm text-muted">No records.</p>;
    return (
      <ul className="space-y-1 text-xs">
        {data.slice(0, 20).map((item, index) => (
          <li key={index} className="rounded bg-elevated px-2 py-1">{JSON.stringify(item).slice(0, 200)}</li>
        ))}
      </ul>
    );
  }
  if (typeof data === "object") {
    const record = data as Record<string, unknown>;
    const scalars = scalarEntries(record);
    const chart = record.chart as { labels?: string[]; series?: { name?: string; data?: number[] }[] } | undefined;
    const table = record.table as Record<string, unknown> | undefined;
    return (
      <div className="space-y-4">
        {scalars.length ? (
          <dl className="grid min-w-0 gap-2 sm:grid-cols-3">
            {scalars.map(([key, value]) => (
              <div key={key} className="min-w-0 rounded-lg border border-line px-3 py-2">
                <dt className="break-words text-[11px] uppercase tracking-wide text-muted">{key.replace(/_/g, " ")}</dt>
                <dd className="mt-0.5 truncate text-sm font-medium">{value}</dd>
              </div>
            ))}
          </dl>
        ) : null}
        {chart?.labels?.length ? (
          <div>
            <p className="mb-1 text-xs font-medium text-muted">{chart.series?.[0]?.name ?? "chart"}</p>
            <div className="space-y-1">
              {chart.labels.map((label, index) => {
                const value = chart.series?.[0]?.data?.[index] ?? 0;
                const max = Math.max(1, ...(chart.series?.[0]?.data ?? [1]));
                return (
                  <div key={label} className="flex items-center gap-2 text-xs">
                    <span className="w-32 truncate text-muted">{label}</span>
                    <span className="h-3 rounded bg-accent" style={{ width: `${Math.max(2, (value / max) * 100)}%` }} aria-hidden="true" />
                    <span className="tabular-nums">{value}</span>
                  </div>
                );
              })}
            </div>
          </div>
        ) : null}
        {table ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <tbody>
                {Object.entries(table).map(([key, value]) => (
                  <tr key={key} className="border-t border-line">
                    <th className="py-1 pr-3 font-medium text-muted">{key}</th>
                    <td className="py-1">{value === null ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {record.note ? <p className="text-[11px] text-muted">{String(record.note)}</p> : null}
        {record.disclaimer ? <p className="text-[11px] text-muted">{String(record.disclaimer)}</p> : null}
      </div>
    );
  }
  return <p className="text-sm">{String(data)}</p>;
}
