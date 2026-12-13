"use client";

import Link from "next/link";
import { Search, X } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { ALL_NAV_ITEMS } from "@/lib/navigation";

interface SearchResult {
  domain: string;
  type: string;
  id: string;
  title: string;
  snippet?: string;
  route?: string;
}

/**
 * Global search: Ctrl/Cmd+K opens a command-style modal with quick routes
 * (primary navigation) plus live API search results on submit.
 */
export function GlobalSearch({ compact = false }: { compact?: boolean }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen(true);
      } else if (event.key === "Escape") {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const quickRoutes = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const items = needle
      ? ALL_NAV_ITEMS.filter((item) => item.label.toLowerCase().includes(needle))
      : ALL_NAV_ITEMS;
    return items.slice(0, 8);
  }, [query]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    try {
      const response = await apiFetch<{ results: SearchResult[] }>(
        `/api/v1/search?q=${encodeURIComponent(query.trim())}&limit=30`,
      );
      setResults(response.results);
    } catch {
      setResults([]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={
          compact
            ? "inline-flex h-11 w-11 items-center justify-center rounded-lg text-muted transition-colors hover:bg-elevated hover:text-ink"
            : "inline-flex h-9 w-full items-center gap-2 rounded-lg border border-line bg-surface px-2.5 text-sm text-muted transition-colors hover:bg-elevated hover:text-ink"
        }
        aria-label="Open global search"
      >
        <Search size={compact ? 19 : 15} aria-hidden="true" className="shrink-0" />
        <span className={compact ? "sr-only" : "min-w-0 flex-1 truncate text-left"}>
          Search everything…
        </span>
        {compact ? null : (
          <kbd className="hidden shrink-0 rounded border border-line bg-elevated px-1 font-mono text-[10px] text-muted sm:inline">
            Ctrl K
          </kbd>
        )}
      </button>

      {open ? (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 px-4 pt-[12vh]"
          role="dialog"
          aria-modal="true"
          aria-label="Global search"
          onClick={() => setOpen(false)}
        >
          <div
            className="card w-full max-w-xl p-3 shadow-xl"
            onClick={(event) => event.stopPropagation()}
          >
            <form onSubmit={(event) => void onSubmit(event)} className="flex gap-2">
              <input
                className="input min-w-0 flex-1"
                placeholder="Search everything."
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                aria-label="Global search"
                autoFocus
              />
              <Button type="submit" size="sm" disabled={loading}>
                {loading ? "…" : "Search"}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => setOpen(false)}
                aria-label="Close search"
              >
                <X size={15} aria-hidden="true" />
              </Button>
            </form>

            {query.trim() ? null : (
              <nav className="mt-3" aria-label="Quick routes">
                <p className="px-1 text-[11px] font-medium uppercase tracking-wide text-muted">
                  Quick routes
                </p>
                <ul className="mt-1 grid max-h-56 grid-cols-2 gap-1 overflow-y-auto">
                  {quickRoutes.map((item) => (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        onClick={() => setOpen(false)}
                        className="block truncate rounded-lg px-2 py-2 text-sm text-ink hover:bg-elevated"
                      >
                        {item.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </nav>
            )}

            {results.length > 0 ? (
              <div className="mt-3 max-h-96 overflow-auto">
                <div className="flex items-center justify-between px-1">
                  <p className="text-xs font-semibold">Global search</p>
                  <button
                    type="button"
                    className="text-xs text-muted"
                    onClick={() => setResults([])}
                  >
                    Close
                  </button>
                </div>
                <ul className="mt-2 space-y-1">
                  {results.map((row) => {
                    const href =
                      row.route?.startsWith("/") && !row.route.includes("/api/")
                        ? row.route
                        : undefined;
                    const content = (
                      <>
                        <p className="truncate text-xs font-medium">{row.title}</p>
                        <p className="truncate text-[11px] text-muted">
                          {row.domain} · {row.type}
                        </p>
                      </>
                    );
                    return (
                      <li key={`${row.domain}-${row.id}`}>
                        {href ? (
                          <Link
                            href={href}
                            onClick={() => setOpen(false)}
                            className="block rounded px-1 py-1 hover:bg-elevated"
                          >
                            {content}
                          </Link>
                        ) : (
                          <div className="px-1 py-1">{content}</div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </>
  );
}
