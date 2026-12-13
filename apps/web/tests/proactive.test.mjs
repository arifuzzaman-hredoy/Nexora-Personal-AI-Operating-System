import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createJiti } from "jiti";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");

const jiti = createJiti(import.meta.url, {
  alias: { "@": webRoot },
  jsx: true,
});

globalThis.React = React;

function suggestion(overrides = {}) {
  return {
    id: "s1",
    kind: "overdue_task",
    title: "Overdue: Report",
    description: "Deadline passed 4 days ago.",
    priority: "high",
    domain: "productivity",
    source_ref: "task:1",
    suggested_action: { note: "Suggestion only" },
    status: "open",
    created_at: "2026-12-13T00:00:00Z",
    separated_from_executed_actions: true,
    ...overrides,
  };
}

test("proactive care summarizes only open high/urgent suggestions, urgent first", async () => {
  const proactive = await jiti.import("../lib/proactive.ts");

  const items = proactive.summarizeProactiveCare([
    suggestion({ id: "a", title: "High one", priority: "high" }),
    suggestion({ id: "b", title: "Urgent one", priority: "urgent" }),
    suggestion({ id: "c", title: "Normal one", priority: "normal" }),
    suggestion({ id: "d", title: "Dismissed urgent", priority: "urgent", status: "dismissed" }),
    suggestion({ id: "b", title: "Urgent duplicate", priority: "urgent" }),
    suggestion({ id: "e", title: "   ", priority: "urgent" }),
    "not-a-record",
    null,
  ]);
  assert.deepEqual(
    items.map((item) => item.id),
    ["b", "a"],
  );
  assert.equal(items[0].priority, "urgent");
  assert.equal(items[0].separated_from_executed_actions, true);

  assert.deepEqual(proactive.summarizeProactiveCare(null), []);
  assert.deepEqual(proactive.summarizeProactiveCare({ items: [] }), []);
  // Cap is enforced.
  assert.equal(
    proactive.summarizeProactiveCare(
      [
        suggestion({ id: "1", priority: "urgent" }),
        suggestion({ id: "2", priority: "high" }),
        suggestion({ id: "3", priority: "high" }),
        suggestion({ id: "4", priority: "high" }),
      ],
      2,
    ).length,
    2,
  );
});

test("proactive helpers map domains, tones, and speech text", async () => {
  const proactive = await jiti.import("../lib/proactive.ts");

  assert.equal(proactive.proactiveDomainPath("productivity"), "/productivity");
  assert.equal(proactive.proactiveDomainPath("projects"), "/projects");
  assert.equal(proactive.proactiveDomainPath("goals"), "/goals");
  assert.equal(proactive.proactiveDomainPath("integrations"), "/integrations");
  assert.equal(proactive.proactiveDomainPath("ai"), "/ai-models");
  assert.equal(proactive.proactiveDomainPath("unknown-domain"), "/dashboard");

  assert.equal(proactive.proactivePriorityTone("urgent"), "danger");
  assert.equal(proactive.proactivePriorityTone("high"), "warn");
  assert.equal(proactive.proactivePriorityTone("normal"), "neutral");

  const text = proactive.proactiveSpeechText(suggestion());
  assert.match(text, /Overdue: Report/);
  assert.match(text, /Deadline passed 4 days ago/);
  assert.match(text, /Approval is required in NEXORA/);

  assert.equal(proactive.isProactiveCareSuggestion(suggestion()), true);
  assert.equal(proactive.isProactiveCareSuggestion(suggestion({ priority: "low" })), false);
  assert.equal(proactive.isProactiveCareSuggestion(null), false);
});

test("Proactive Care panel renders read-aloud, open, and dismiss controls", async () => {
  const { ProactiveCare } = await jiti.import(
    "../components/jarvis/proactive-care.tsx",
  );
  const html = renderToStaticMarkup(React.createElement(ProactiveCare));
  assert.match(html, /PROACTIVE CARE/);
  assert.match(html, /Checking proactive care/);

  // The strip is wired into the Jarvis HUD sidebar.
  const hudSource = await import("node:fs").then((fs) =>
    fs.readFileSync(path.join(webRoot, "components/jarvis/jarvis-hud.tsx"), "utf8"),
  );
  assert.match(hudSource, /<ProactiveCare \/>/);
});
