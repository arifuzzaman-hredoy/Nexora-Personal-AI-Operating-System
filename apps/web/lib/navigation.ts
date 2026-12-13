/**
 * Single source of truth for primary navigation (grouped shell IA).
 *
 * Icons are referenced by string key (`icon`) and mapped to Lucide
 * components in `app-shell.tsx`, keeping this module pure and testable.
 */

export interface NavItem {
  href: string;
  label: string;
  icon: string;
}

export interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
  /** Collapsed by default; auto-expands when one of its routes is active. */
  collapsible?: boolean;
}

export const NAV_GROUPS: readonly NavGroup[] = [
  {
    id: "core",
    label: "Core",
    items: [
      { href: "/jarvis", label: "Jarvis HUD", icon: "sparkles" },
      { href: "/chat", label: "Chat", icon: "message" },
      { href: "/dashboard", label: "Overview", icon: "overview" },
      { href: "/memory", label: "Memory", icon: "memory" },
      { href: "/knowledge", label: "Knowledge", icon: "knowledge" },
    ],
  },
  {
    id: "agent",
    label: "Agent & Control",
    items: [
      { href: "/workflows", label: "Workflows", icon: "workflow" },
      { href: "/approvals", label: "Approvals", icon: "approvals" },
      { href: "/computer-control", label: "Computer Control", icon: "computer" },
      { href: "/devices", label: "Devices", icon: "devices" },
      { href: "/ai-automation", label: "AI & Automation", icon: "bot" },
      { href: "/ai-models", label: "AI Models", icon: "cpu" },
    ],
  },
  {
    id: "life",
    label: "Life Domains",
    collapsible: true,
    items: [
      { href: "/personal", label: "Personal", icon: "user" },
      { href: "/productivity", label: "Productivity", icon: "productivity" },
      { href: "/projects", label: "Projects", icon: "projects" },
      { href: "/goals", label: "Goals", icon: "goals" },
      { href: "/career", label: "Career", icon: "career" },
      { href: "/academics", label: "Academics", icon: "academics" },
      { href: "/skills-learning", label: "Skills & Learning", icon: "skills" },
      { href: "/finance", label: "Finance", icon: "finance" },
      { href: "/health-fitness", label: "Health & Fitness", icon: "health" },
      { href: "/relationships", label: "Relationships", icon: "relationships" },
      { href: "/extracurricular", label: "Extracurricular", icon: "extracurricular" },
      { href: "/digital-life", label: "Digital Life", icon: "digital-life" },
    ],
  },
  {
    id: "system",
    label: "System",
    items: [
      { href: "/analytics", label: "Analytics", icon: "analytics" },
      { href: "/observability", label: "Observability", icon: "observability" },
      { href: "/integrations", label: "Integrations", icon: "integrations" },
      { href: "/settings", label: "Settings", icon: "settings" },
    ],
  },
];

export const ALL_NAV_ITEMS: readonly NavItem[] = NAV_GROUPS.flatMap((group) => group.items);

/** Routes that get the dedicated full-viewport workspace frame (no page padding). */
export function isWorkspaceRoute(pathname: string | null | undefined): boolean {
  if (!pathname) return false;
  return (
    pathname === "/chat" ||
    pathname.startsWith("/chat/") ||
    pathname === "/jarvis" ||
    pathname.startsWith("/jarvis/")
  );
}

export function isNavItemActive(item: NavItem, pathname: string | null | undefined): boolean {
  if (!pathname) return false;
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

/** Longest-prefix match so nested routes (e.g. /memory/[id]) title correctly. */
export function navItemForPath(pathname: string | null | undefined): NavItem | null {
  if (!pathname) return null;
  let best: NavItem | null = null;
  for (const item of ALL_NAV_ITEMS) {
    if (isNavItemActive(item, pathname)) {
      if (!best || item.href.length > best.href.length) best = item;
    }
  }
  return best;
}

export function pageTitleForPath(pathname: string | null | undefined): string {
  return navItemForPath(pathname)?.label ?? "NEXORA";
}

export function groupContainsPath(group: NavGroup, pathname: string | null | undefined): boolean {
  return group.items.some((item) => isNavItemActive(item, pathname));
}
