"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useState } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { mutate } from "@/lib/client";
import type { User } from "@/lib/types";

const NAV = [
  { href: "/chat", label: "Chat" },
  { href: "/memory", label: "Memory" },
  { href: "/dashboard", label: "Dashboard" },
  { href: "/settings", label: "Settings" },
];

function NavLink({ href, label }: { href: string; label: string }) {
  const pathname = usePathname();
  const active = pathname === href || pathname.startsWith(`${href}/`);
  return (
    <Link
      href={href}
      className={`flex items-center rounded-lg px-3 py-2 text-sm transition-colors ${
        active
          ? "bg-accent-soft font-medium text-accent"
          : "text-muted hover:bg-elevated hover:text-ink"
      }`}
      aria-current={active ? "page" : undefined}
    >
      {label}
    </Link>
  );
}

export function AppShell({ user, mode, children }: { user: User; mode: string; children: ReactNode }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function logout() {
    setBusy(true);
    setError(null);
    try {
      await mutate<void>("/api/v1/auth/logout", { method: "POST" });
      router.replace("/login");
      router.refresh();
    } catch {
      setError("Could not sign out. Please retry.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[240px_1fr]">
      <aside className="hidden border-r border-line bg-surface md:flex md:flex-col md:justify-between md:p-4">
        <div>
          <div className="px-2 py-3">
            <Link href="/dashboard" className="text-sm font-semibold tracking-[0.18em]">
              NEXORA
            </Link>
            <p className="mt-1 text-[11px] text-muted">Personal AI Operating System</p>
          </div>
          <nav className="mt-4 space-y-1" aria-label="Primary">
            {NAV.map((item) => (
              <NavLink key={item.href} {...item} />
            ))}
            <span className="mt-3 block px-3 text-[11px] uppercase tracking-wide text-muted">
              More modules in Phase 5
            </span>
          </nav>
        </div>
        <div className="space-y-2 border-t border-line pt-3">
          <p className="truncate px-2 text-xs text-muted" title={user.email}>
            {user.email}
          </p>
          <p className="px-2 text-[11px] text-muted">Mode: {mode}</p>
          <div className="flex items-center gap-2 px-1">
            <ThemeToggle />
            <button
              type="button"
              onClick={logout}
              disabled={busy}
              className="rounded-lg px-2 py-1.5 text-xs text-muted transition-colors hover:bg-elevated hover:text-ink disabled:opacity-60"
            >
              {busy ? "Signing out…" : "Sign out"}
            </button>
          </div>
          {error ? <p className="px-2 text-[11px] text-danger">{error}</p> : null}
        </div>
      </aside>

      <div className="flex min-h-dvh flex-col">
        <header className="flex items-center justify-between border-b border-line bg-surface px-4 py-3 md:hidden">
          <span className="text-sm font-semibold tracking-[0.18em]">NEXORA</span>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <button
              type="button"
              onClick={logout}
              disabled={busy}
              className="text-xs text-muted underline-offset-2 hover:underline disabled:opacity-60"
            >
              Sign out
            </button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-8 md:py-8">{children}</main>
      </div>
    </div>
  );
}
