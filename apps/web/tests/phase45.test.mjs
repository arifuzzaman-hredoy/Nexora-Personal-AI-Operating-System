import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createJiti } from "jiti";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");
const jiti = createJiti(import.meta.url, { alias: { "@": webRoot }, jsx: true });
globalThis.React = React;

const REQUIRED_NAV = [
  "Overview", "Personal", "Productivity", "Academics", "Skills & Learning", "Career",
  "Projects", "Health & Fitness", "Relationships", "Finance", "Extracurricular", "Goals",
  "Knowledge", "Digital Life", "AI & Automation", "Analytics", "Integrations",
  "Computer Control", "Workflows", "Approvals", "Settings",
];

test("app shell exposes all required Phase 4 + Phase 5 navigation", () => {
  const source =
    readFileSync(path.join(webRoot, "components/app-shell.tsx"), "utf8") +
    readFileSync(path.join(webRoot, "lib/navigation.ts"), "utf8");
  for (const label of REQUIRED_NAV) {
    assert.ok(source.includes(`"${label}"`), `missing nav label: ${label}`);
  }
});

test("required module routes exist", () => {
  const appDir = path.join(webRoot, "app/(app)");
  const routes = [
    "personal", "productivity", "academics", "skills-learning", "career", "projects",
    "health-fitness", "relationships", "finance", "extracurricular", "goals", "knowledge",
    "digital-life", "ai-automation", "analytics", "integrations", "computer-control",
    "workflows", "approvals", "settings", "dashboard",
  ];
  for (const route of routes) {
    assert.ok(readFileSync(path.join(appDir, route, "page.tsx"), "utf8").length > 50, `route ${route}`);
  }
});

test("ModuleDashboard renders title + search + form scaffolding + empty/loading states", async () => {
  const { ModuleDashboard } = await jiti.import("../components/module-dashboard.tsx");
  const html = renderToStaticMarkup(
    React.createElement(ModuleDashboard, {
      title: "Productivity",
      apiPath: "/api/v1/productivity/tasks",
      titleField: "title",
      fields: [
        { name: "title", label: "Title", required: true },
        { name: "priority", label: "Priority", type: "select", options: ["low", "high"] },
      ],
    })
  );
  assert.match(html, /Productivity/);
  assert.match(html, /Search/);
  assert.match(html, /Loading/);
  assert.match(html, /Add record/);
});

test("ModuleDashboard form validation helpers are present + safe rendering (no dangerouslySetInnerHTML)", async () => {
  const source = readFileSync(path.join(webRoot, "components/module-dashboard.tsx"), "utf8");
  assert.ok(!source.includes("dangerouslySetInnerHTML"));
  assert.match(source, /is required\./);
  assert.match(source, /role="alert"/);
});

test("ComputerControl console renders safety + emergency stop + permission scaffolding", async () => {
  const { ComputerControlConsole } = await jiti.import("../components/computer-control.tsx");
  const html = renderToStaticMarkup(React.createElement(ComputerControlConsole));
  assert.match(html, /Emergency stop/);
  assert.match(html, /Computer-control console/);
});

test("ApprovalCenter renders approval + re-auth scaffolding", async () => {
  const { ApprovalCenter } = await jiti.import("../components/approval-center.tsx");
  const html = renderToStaticMarkup(React.createElement(ApprovalCenter));
  assert.match(html, /Orchestrator proposals/);
  assert.match(html, /Workflow checkpoints/);
});

test("WorkflowMonitor renders templates + monitor + scheduling scaffolding", async () => {
  const { WorkflowMonitor } = await jiti.import("../components/workflow-monitor.tsx");
  const html = renderToStaticMarkup(React.createElement(WorkflowMonitor));
  assert.match(html, /Workflow templates/);
  assert.match(html, /Workflow monitor/);
  assert.match(html, /Scheduled automation/);
});

test("IntegrationManagement renders providers scaffolding + no secrets in chat", async () => {
  const { IntegrationManagement } = await jiti.import("../components/integration-management.tsx");
  const html = renderToStaticMarkup(React.createElement(IntegrationManagement));
  assert.match(html, /Integrations|Loading/);
  const source = readFileSync(path.join(webRoot, "components/integration-management.tsx"), "utf8");
  assert.match(source, /Never paste secrets into chat/i);
});
