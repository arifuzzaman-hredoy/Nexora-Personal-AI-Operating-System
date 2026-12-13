import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createJiti } from "jiti";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");
const read = (rel) => readFileSync(path.join(webRoot, rel), "utf8");

const jiti = createJiti(import.meta.url, {
  alias: { "@": webRoot },
  jsx: true,
});

globalThis.React = React;

test("navigation model groups match the shell IA (27 items, Life collapsible)", async () => {
  const nav = await jiti.import("../lib/navigation.ts");

  assert.deepEqual(
    nav.NAV_GROUPS.map((group) => group.label),
    ["Core", "Agent & Control", "Life Domains", "System"],
  );
  assert.deepEqual(
    nav.NAV_GROUPS.map((group) => group.items.length),
    [5, 6, 12, 4],
  );
  assert.equal(nav.ALL_NAV_ITEMS.length, 27);
  assert.equal(nav.NAV_GROUPS[2].collapsible, true);

  assert.deepEqual(
    nav.NAV_GROUPS[0].items.map((item) => item.label),
    ["Jarvis HUD", "Chat", "Overview", "Memory", "Knowledge"],
  );
  assert.deepEqual(
    nav.NAV_GROUPS[3].items.map((item) => item.href),
    ["/analytics", "/observability", "/integrations", "/settings"],
  );

  // Workspace routes get the full-viewport frame; everything else scrolls.
  assert.equal(nav.isWorkspaceRoute("/chat"), true);
  assert.equal(nav.isWorkspaceRoute("/jarvis"), true);
  assert.equal(nav.isWorkspaceRoute("/jarvis/extra"), true);
  assert.equal(nav.isWorkspaceRoute("/dashboard"), false);
  assert.equal(nav.isWorkspaceRoute("/chatty"), false);
  assert.equal(nav.isWorkspaceRoute(null), false);

  // Longest-prefix titles for nested routes.
  assert.equal(nav.pageTitleForPath("/memory/abc-123"), "Memory");
  assert.equal(nav.pageTitleForPath("/computer-control"), "Computer Control");
  assert.equal(nav.pageTitleForPath("/unknown/path"), "NEXORA");
  assert.equal(
    nav.groupContainsPath(nav.NAV_GROUPS[2], "/health-fitness"),
    true,
  );
  assert.equal(nav.groupContainsPath(nav.NAV_GROUPS[2], "/settings"), false);
});

test("app shell implements grouped nav, 72px rail, 56px header, and drawer", () => {
  const shell = read("components/app-shell.tsx");

  // Grouped navigation + collapse rail widths.
  assert.match(shell, /NAV_GROUPS/);
  assert.match(shell, /w-\[72px\]/);
  assert.match(shell, /w-64/);
  assert.match(shell, /Collapse sidebar/);
  assert.match(shell, /Expand sidebar/);

  // 56px sticky header with title, search, quick pills, mode, user menu.
  assert.match(shell, /h-14/);
  assert.match(shell, /pageTitleForPath/);
  assert.match(shell, /GlobalSearch/);
  assert.match(shell, /quickPill\("\/jarvis", "Jarvis"/);
  assert.match(shell, /quickPill\("\/chat", "Chat"/);
  assert.match(shell, /NotificationCenter/);
  assert.match(shell, /ThemeToggle/);
  assert.match(shell, /Account menu/);
  assert.match(shell, /Sign out/);

  // Slide-over drawer: backdrop, Escape-to-close, 44px touch targets.
  assert.match(shell, /aria-modal="true"/);
  assert.match(shell, /Escape/);
  assert.match(shell, /min-h-\[44px\]/);
  assert.match(shell, /translate-x-0/);

  // Standard container vs workspace frame.
  assert.match(shell, /max-w-\[1440px\]/);
  assert.match(shell, /isWorkspaceRoute/);

  // Ctrl+K global search modal.
  const search = read("components/global-search.tsx");
  assert.match(search, /ctrlKey|metaKey/);
  assert.match(search, /Quick routes/);
  assert.match(search, /Search everything/);
});

test("PageHeader renders title, subtitle, badge, and actions", async () => {
  const { PageHeader } = await jiti.import("../components/ui/page-header.tsx");
  const html = renderToStaticMarkup(
    React.createElement(PageHeader, {
      title: "Overview",
      subtitle: "Everything at a glance",
      badge: React.createElement("span", null, "MODE BADGE"),
      actions: React.createElement("span", null, "ACTION SLOT"),
    }),
  );
  assert.match(html, /Overview/);
  assert.match(html, /Everything at a glance/);
  assert.match(html, /MODE BADGE/);
  assert.match(html, /ACTION SLOT/);

  // SimplePage (all life-domain pages) is built on PageHeader.
  assert.match(read("components/module-dashboard.tsx"), /PageHeader/);
  assert.ok(existsSync(path.join(webRoot, "app/(app)/loading.tsx")));
});

test("dashboard uses the 12-column bento with quick-launch cards", () => {
  const dashboard = read("app/(app)/dashboard/page.tsx");
  assert.match(dashboard, /lg:grid-cols-12/);
  assert.match(dashboard, /lg:col-span-8/);
  assert.match(dashboard, /Pending approvals/);
  assert.match(dashboard, /Jarvis HUD/);
  assert.match(dashboard, /PageHeader/);
});

test("chat and jarvis workspaces use dedicated full-height layouts", () => {
  const chat = read("components/chat/chat-workspace.tsx");
  assert.match(chat, /max-w-3xl/);
  assert.match(chat, /showSidebar/);
  assert.match(chat, /Toggle conversations sidebar/);
  assert.match(chat, /VoiceLevelBars/);
  assert.doesNotMatch(chat, /setVoiceLevel/);

  const hud = read("components/jarvis/jarvis-hud.tsx");
  assert.match(hud, /xl:grid-cols-\[300px_minmax\(0,1fr\)_340px\]/);
  assert.match(hud, /min-h-0/);
  // Right rail panels live outside the left aside now.
  const rightRail = hud.slice(hud.indexOf('aria-label="Vision and briefing panels"'));
  assert.match(rightRail, /<VisionControls \/>/);
  assert.match(rightRail, /<SoulCard \/>/);

  // Laptop polish: stale Step-3 eyebrow gone; canvas scales with viewport.
  assert.doesNotMatch(hud, /STEP 3 \/\/ JARVIS HUD/);
  const canvas = read("components/jarvis/jarvis-hud-canvas.tsx");
  assert.match(canvas, /h-\[38vh\]/);
  assert.match(canvas, /max-h-\[380px\]/);
  assert.match(canvas, /min-h-\[240px\]/);
});
