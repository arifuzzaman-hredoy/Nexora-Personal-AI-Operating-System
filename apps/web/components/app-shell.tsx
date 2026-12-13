"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Blocks,
  BookOpen,
  Bot,
  Brain,
  Briefcase,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Cpu,
  Eye,
  FolderKanban,
  Globe,
  GraduationCap,
  HeartPulse,
  Laptop,
  LayoutDashboard,
  Lightbulb,
  ListTodo,
  LogOut,
  Menu,
  MessageSquare,
  Monitor,
  Puzzle,
  Settings,
  Sparkles,
  Target,
  User,
  Users,
  Wallet,
  Workflow,
  X,
  type LucideIcon,
} from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { GlobalSearch } from "@/components/global-search";
import { NotificationCenter } from "@/components/notification-center";
import { ThemeToggle } from "@/components/theme-toggle";
import { Badge } from "@/components/ui/badge";
import { mutate } from "@/lib/client";
import {
  NAV_GROUPS,
  groupContainsPath,
  isNavItemActive,
  isWorkspaceRoute,
  pageTitleForPath,
  type NavGroup,
  type NavItem,
} from "@/lib/navigation";
import type { User as UserRecord } from "@/lib/types";

const NAV_ICONS: Record<string, LucideIcon> = {
  sparkles: Sparkles,
  message: MessageSquare,
  overview: LayoutDashboard,
  memory: Brain,
  knowledge: BookOpen,
  workflow: Workflow,
  approvals: ClipboardCheck,
  computer: Monitor,
  devices: Laptop,
  bot: Bot,
  cpu: Cpu,
  user: User,
  productivity: ListTodo,
  projects: FolderKanban,
  goals: Target,
  career: Briefcase,
  academics: GraduationCap,
  skills: Lightbulb,
  finance: Wallet,
  health: HeartPulse,
  relationships: Users,
  extracurricular: Puzzle,
  "digital-life": Globe,
  analytics: Activity,
  observability: Eye,
  integrations: Blocks,
  settings: Settings,
};

function NavIcon({ iconKey, size = 18 }: { iconKey: string; size?: number }) {
  const Icon = NAV_ICONS[iconKey] ?? ChevronRight;
  return <Icon size={size} strokeWidth={1.9} aria-hidden="true" className="shrink-0" />;
}

function NavItemLink({
  item,
  collapsed = false,
  touch = false,
  onNavigate,
}: {
  item: NavItem;
  collapsed?: boolean;
  touch?: boolean;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const active = isNavItemActive(item, pathname);
  const stateClasses = active
    ? "bg-accent-soft font-medium text-accent"
    : "text-muted hover:bg-elevated hover:text-ink";
  if (collapsed) {
    return (
      <Link
        href={item.href}
        onClick={onNavigate}
        title={item.label}
        aria-label={item.label}
        aria-current={active ? "page" : undefined}
        className={`mx-auto flex h-11 w-11 items-center justify-center rounded-lg transition-colors ${stateClasses}`}
      >
        <NavIcon iconKey={item.icon} />
        <span className="sr-only">{item.label}</span>
      </Link>
    );
  }
  return (
    <Link
      href={item.href}
      onClick={onNavigate}
      aria-current={active ? "page" : undefined}
      className={`flex items-center gap-2.5 rounded-lg px-3 text-sm transition-colors ${
        touch ? "min-h-[44px] py-2.5" : "min-h-10 py-2"
      } ${stateClasses}`}
    >
      <NavIcon iconKey={item.icon} />
      <span className="min-w-0 flex-1 truncate">{item.label}</span>
    </Link>
  );
}

function NavGroupSection({
  group,
  collapsed = false,
  touch = false,
  onNavigate,
}: {
  group: NavGroup;
  collapsed?: boolean;
  touch?: boolean;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const [userOpen, setUserOpen] = useState<boolean | null>(null);
  const containsActive = groupContainsPath(group, pathname);
  // Collapsible groups (Life Domains): collapsed by default, auto-open when
  // one of their routes is active, and always fully shown in the icon rail.
  const open = collapsed || !group.collapsible || (userOpen ?? containsActive);

  return (
    <section aria-label={group.label}>
      {group.collapsible && !collapsed ? (
        <button
          type="button"
          onClick={() => setUserOpen((value) => !(value ?? containsActive))}
          aria-expanded={open}
          className="flex w-full items-center justify-between rounded-lg px-3 py-1.5 text-left text-[11px] font-semibold uppercase tracking-[0.14em] text-muted transition-colors hover:text-ink"
        >
          <span>{group.label}</span>
          <ChevronDown
            size={15}
            aria-hidden="true"
            className={`shrink-0 transition-transform duration-200 ${open ? "" : "-rotate-90"}`}
          />
        </button>
      ) : collapsed ? (
        <div className="mx-auto my-1.5 h-px w-8 bg-line" role="separator">
          <span className="sr-only">{group.label}</span>
        </div>
      ) : (
        <h2 className="px-3 pb-1.5 pt-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">
          {group.label}
        </h2>
      )}
      {open ? (
        <ul className={collapsed ? "space-y-1" : "space-y-0.5"}>
          {group.items.map((item) => (
            <li key={item.href}>
              <NavItemLink item={item} collapsed={collapsed} touch={touch} onNavigate={onNavigate} />
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function modeTone(mode: string): "ok" | "warn" | "neutral" {
  if (mode === "autonomous") return "ok";
  if (mode === "assisted") return "warn";
  return "neutral";
}

function UserMenu({
  user,
  mode,
  busy,
  error,
  onLogout,
}: {
  user: UserRecord;
  mode: string;
  busy: boolean;
  error: string | null;
  onLogout: () => void;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const initial = (user.display_name || user.email || "N").trim().charAt(0).toUpperCase();

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label="Account menu"
        className="flex min-h-[44px] items-center gap-2 rounded-lg px-1.5 py-1 transition-colors hover:bg-elevated sm:px-2"
      >
        <span
          aria-hidden="true"
          className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-accent text-xs font-semibold text-white"
        >
          {initial}
        </span>
        <span className="hidden max-w-28 text-left xl:block">
          <span className="block truncate text-sm font-medium leading-tight">
            {user.display_name || user.email}
          </span>
          <span className="block truncate text-[11px] leading-tight text-muted">{user.email}</span>
        </span>
        <ChevronDown size={15} aria-hidden="true" className="hidden shrink-0 text-muted sm:block" />
      </button>
      {open ? (
        <div
          role="menu"
          className="absolute right-0 top-full z-40 mt-2 w-64 rounded-xl border border-line bg-surface p-3 shadow-lg"
        >
          <p className="truncate text-sm font-medium" title={user.email}>
            {user.display_name || user.email}
          </p>
          <p className="mt-0.5 truncate text-xs text-muted" title={user.email}>
            {user.email}
          </p>
          <p className="mt-2 flex items-center justify-between text-xs text-muted">
            <span>Operating mode</span>
            <span className="capitalize text-ink">{mode}</span>
          </p>
          <button
            type="button"
            role="menuitem"
            onClick={onLogout}
            disabled={busy}
            className="mt-3 flex min-h-[44px] w-full items-center gap-2 rounded-lg border border-line px-3 text-sm text-ink transition-colors hover:bg-elevated disabled:opacity-60"
          >
            <LogOut size={16} aria-hidden="true" />
            {busy ? "Signing out…" : "Sign out"}
          </button>
          {error ? (
            <p className="mt-2 text-[11px] text-danger" role="alert">
              {error}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function AppShell({
  user,
  mode,
  children,
}: {
  user: UserRecord;
  mode: string;
  children: ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerVisible, setDrawerVisible] = useState(false);

  const workspace = isWorkspaceRoute(pathname);
  const title = pageTitleForPath(pathname);

  useEffect(() => {
    try {
      setCollapsed(window.localStorage.getItem("nexora-nav-collapsed") === "1");
    } catch {
      /* storage unavailable */
    }
  }, []);

  function toggleCollapsed() {
    setCollapsed((value) => {
      const next = !value;
      try {
        window.localStorage.setItem("nexora-nav-collapsed", next ? "1" : "0");
      } catch {
        /* storage unavailable */
      }
      return next;
    });
  }

  function openDrawer() {
    setDrawerOpen(true);
    requestAnimationFrame(() => requestAnimationFrame(() => setDrawerVisible(true)));
  }

  function closeDrawer() {
    setDrawerVisible(false);
    window.setTimeout(() => setDrawerOpen(false), 200);
  }

  useEffect(() => {
    if (!drawerOpen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") closeDrawer();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previous;
      document.removeEventListener("keydown", onKeyDown);
    };
    // closeDrawer is stable enough for this effect's lifetime.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [drawerOpen]);

  async function logout() {
    setBusy(true);
    setError(null);
    try {
      await mutate<void>("/api/v1/auth/logout", { method: "POST" });
      setDrawerOpen(false);
      router.replace("/login");
      router.refresh();
    } catch {
      setError("Could not sign out. Please retry.");
    } finally {
      setBusy(false);
    }
  }

  const quickPill = (href: string, label: string, Icon: LucideIcon) => {
    const active = isWorkspaceRoute(pathname) && pathname?.startsWith(href);
    return (
      <Link
        href={href}
        aria-current={active ? "page" : undefined}
        className={`hidden h-9 items-center gap-1.5 rounded-full border px-3 text-sm font-medium transition-colors sm:inline-flex ${
          active
            ? "border-accent/50 bg-accent-soft text-accent"
            : "border-line text-muted hover:bg-elevated hover:text-ink"
        }`}
      >
        <Icon size={15} aria-hidden="true" />
        {label}
      </Link>
    );
  };

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-canvas text-ink">
      {/* Desktop sidebar: expanded 256px <-> compact icon rail 72px */}
      <aside
        className={`z-30 hidden shrink-0 flex-col border-r border-line bg-surface transition-[width] duration-200 lg:flex ${
          collapsed ? "w-[72px]" : "w-64"
        }`}
      >
        <div
          className={`flex h-14 shrink-0 items-center border-b border-line ${
            collapsed ? "flex-col justify-center gap-1 py-1.5" : "justify-between px-3"
          }`}
        >
          <Link
            href="/dashboard"
            className="flex min-w-0 items-center gap-2"
            aria-label="NEXORA home"
          >
            <span
              aria-hidden="true"
              className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-accent text-sm font-bold text-white"
            >
              N
            </span>
            {collapsed ? null : (
              <span className="min-w-0">
                <span className="block truncate text-sm font-semibold tracking-[0.18em]">
                  NEXORA
                </span>
                <span className="block truncate text-[10px] text-muted">
                  Personal AI Operating System
                </span>
              </span>
            )}
          </Link>
          <button
            type="button"
            onClick={toggleCollapsed}
            aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-muted transition-colors hover:bg-elevated hover:text-ink"
          >
            {collapsed ? (
              <ChevronRight size={17} aria-hidden="true" />
            ) : (
              <ChevronLeft size={17} aria-hidden="true" />
            )}
          </button>
        </div>
        <nav
          className={`min-h-0 flex-1 overflow-y-auto ${collapsed ? "px-2 py-3" : "px-2.5 py-3"}`}
          aria-label="Primary"
        >
          <div className="space-y-5">
            {NAV_GROUPS.map((group) => (
              <NavGroupSection key={group.id} group={group} collapsed={collapsed} />
            ))}
          </div>
        </nav>
      </aside>

      {/* Mobile / tablet slide-over drawer */}
      {drawerOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button
            type="button"
            aria-label="Close navigation"
            onClick={closeDrawer}
            className={`absolute inset-0 bg-black/40 transition-opacity duration-200 ${
              drawerVisible ? "opacity-100" : "opacity-0"
            }`}
          />
          <aside
            className={`absolute inset-y-0 left-0 flex w-[280px] max-w-[86vw] flex-col bg-surface shadow-xl transition-transform duration-200 ${
              drawerVisible ? "translate-x-0" : "-translate-x-full"
            }`}
          >
            <div className="flex h-14 shrink-0 items-center justify-between border-b border-line px-3">
              <span className="flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className="grid h-8 w-8 place-items-center rounded-lg bg-accent text-sm font-bold text-white"
                >
                  N
                </span>
                <span className="text-sm font-semibold tracking-[0.18em]">NEXORA</span>
              </span>
              <button
                type="button"
                onClick={closeDrawer}
                aria-label="Close navigation"
                className="grid h-11 w-11 place-items-center rounded-lg text-muted transition-colors hover:bg-elevated hover:text-ink"
              >
                <X size={19} aria-hidden="true" />
              </button>
            </div>
            <nav className="min-h-0 flex-1 overflow-y-auto px-2.5 py-3" aria-label="Primary">
              <div className="space-y-5">
                {NAV_GROUPS.map((group) => (
                  <NavGroupSection
                    key={group.id}
                    group={group}
                    touch
                    onNavigate={() => setDrawerOpen(false)}
                  />
                ))}
              </div>
            </nav>
            <div className="shrink-0 space-y-2 border-t border-line p-3">
              <p className="truncate px-1 text-xs text-muted" title={user.email}>
                {user.email} · <span className="capitalize">{mode}</span>
              </p>
              <button
                type="button"
                onClick={() => void logout()}
                disabled={busy}
                className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg border border-line px-3 text-sm text-ink transition-colors hover:bg-elevated disabled:opacity-60"
              >
                <LogOut size={16} aria-hidden="true" />
                {busy ? "Signing out…" : "Sign out"}
              </button>
              {error ? (
                <p className="px-1 text-[11px] text-danger" role="alert">
                  {error}
                </p>
              ) : null}
            </div>
          </aside>
        </div>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        {/* 56px sticky top header (all breakpoints) */}
        <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-1.5 border-b border-line bg-surface/95 px-3 backdrop-blur sm:gap-2 sm:px-4">
          <button
            type="button"
            onClick={openDrawer}
            aria-expanded={drawerOpen}
            aria-label="Open navigation"
            className="grid h-11 w-11 shrink-0 place-items-center rounded-lg text-muted transition-colors hover:bg-elevated hover:text-ink lg:hidden"
          >
            <Menu size={20} aria-hidden="true" />
          </button>
          <span className="min-w-0 flex-1 truncate text-sm font-semibold sm:text-base md:flex-none" title={title}>
            {title}
          </span>

          <div className="mx-auto hidden w-full max-w-md flex-1 px-2 md:block">
            <GlobalSearch />
          </div>
          <div className="shrink-0 md:hidden">
            <GlobalSearch compact />
          </div>

          <div className="ml-auto flex shrink-0 items-center gap-1.5 sm:gap-2">
            {quickPill("/jarvis", "Jarvis", Sparkles)}
            {quickPill("/chat", "Chat", MessageSquare)}
            <span className="hidden lg:inline-flex">
              <Badge tone={modeTone(mode)}>
                <span className="capitalize">Mode: {mode}</span>
              </Badge>
            </span>
            <NotificationCenter />
            <ThemeToggle />
            <UserMenu user={user} mode={mode} busy={busy} error={error} onLogout={() => void logout()} />
          </div>
        </header>

        {workspace ? (
          <main className="min-h-0 flex-1 overflow-hidden">
            <div className="h-full min-h-0">{children}</div>
          </main>
        ) : (
          <main className="min-h-0 flex-1 overflow-y-auto">
            <div className="mx-auto w-full max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8">
              {children}
            </div>
          </main>
        )}
      </div>
    </div>
  );
}
