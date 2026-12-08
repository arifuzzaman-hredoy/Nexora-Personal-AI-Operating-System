"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";

interface SearchResult { domain: string; type: string; id: string; title: string; snippet?: string; route?: string }

export function GlobalSearch() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    try {
      const response = await apiFetch<{ results: SearchResult[] }>(`/api/v1/search?q=${encodeURIComponent(query.trim())}&limit=30`);
      setResults(response.results);
      setOpen(true);
    } catch { setResults([]); } finally { setLoading(false); }
  }

  return (
    <div className="relative">
      <form onSubmit={(event) => void onSubmit(event)} className="flex gap-2">
        <input className="input max-w-xs" placeholder="Search everything…" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Global search" />
        <Button type="submit" size="sm" disabled={loading}>{loading ? "…" : "Search"}</Button>
      </form>
      {open ? (
        <div className="absolute z-40 mt-2 max-h-96 w-96 overflow-auto rounded-xl border border-line bg-surface p-3 shadow-lg">
          <div className="flex items-center justify-between"><p className="text-xs font-semibold">Global search</p><button type="button" className="text-xs text-muted" onClick={() => setOpen(false)}>Close</button></div>
          {results.length === 0 ? <p className="mt-2 text-xs text-muted">No matches.</p> : (
            <ul className="mt-2 space-y-1">
              {results.map((row) => {
                const href = row.route?.startsWith("/") && !row.route.includes("/api/") ? row.route : undefined;
                const content = (
                  <>
                    <p className="truncate text-xs font-medium">{row.title}</p>
                    <p className="truncate text-[11px] text-muted">{row.domain} · {row.type}</p>
                  </>
                );
                return <li key={`${row.domain}-${row.id}`}>{href ? <Link href={href} className="block rounded px-1 py-1 hover:bg-elevated">{content}</Link> : <div className="px-1 py-1">{content}</div>}</li>;
              })}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}
