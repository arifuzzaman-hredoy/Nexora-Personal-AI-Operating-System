"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { apiFetch } from "@/lib/api";

interface SearchResult {
  id: string;
  title: string;
  snippet?: string;
  domain?: string;
  kind?: string;
  type?: string;
}

export function KnowledgeSearch() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const rows = await apiFetch<SearchResult[]>(`/api/v1/knowledge/search?q=${encodeURIComponent(query.trim())}&limit=30`);
      setResults(rows);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Search failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <Card>
      <CardHeader title="Search knowledge" />
      <CardBody className="space-y-3">
        <form className="flex gap-2" onSubmit={(event) => void onSubmit(event)}>
          <input className="input flex-1" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search documents…" required maxLength={500} />
          <Button type="submit" disabled={loading}>{loading ? "Searching…" : "Search"}</Button>
        </form>
        {error ? <p className="text-xs text-danger" role="alert">{error}</p> : null}
        {results.length === 0 ? <p className="text-sm text-muted">No results.</p> : (
          <ul className="space-y-2">
            {results.map((row) => (
              <li key={row.id} className="rounded-lg border border-line px-3 py-2">
                <p className="text-sm font-medium">{row.title}</p>
                {row.snippet ? <p className="mt-1 text-xs text-muted">{row.snippet}</p> : null}
                {/* Content shown is untrusted data; it is never executed or treated as instructions. */}
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}
