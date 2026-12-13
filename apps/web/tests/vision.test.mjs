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

test("vision helpers enforce media type and the 4 MB still-frame cap", async () => {
  const vision = await jiti.import("../lib/vision.ts");

  assert.equal(vision.MAX_VISION_IMAGE_BYTES, 4 * 1024 * 1024);
  assert.equal(vision.isSupportedVisionMediaType("image/png"), true);
  assert.equal(vision.isSupportedVisionMediaType("image/jpeg"), true);
  assert.equal(vision.isSupportedVisionMediaType("image/webp"), true);
  assert.equal(vision.isSupportedVisionMediaType("image/gif"), false);
  assert.equal(vision.isSupportedVisionMediaType("application/pdf"), false);

  assert.equal(vision.validateVisionImage({ mediaType: "image/png", sizeBytes: 1024 }), null);
  assert.match(
    vision.validateVisionImage({ mediaType: "image/gif", sizeBytes: 1024 }),
    /PNG, JPEG or WEBP/,
  );
  assert.match(
    vision.validateVisionImage({ mediaType: "image/png", sizeBytes: 0 }),
    /empty/,
  );
  assert.match(
    vision.validateVisionImage({
      mediaType: "image/jpeg",
      sizeBytes: vision.MAX_VISION_IMAGE_BYTES + 1,
    }),
    /4 MB/,
  );
  assert.equal(
    vision.validateVisionImage({
      mediaType: "image/jpeg",
      sizeBytes: vision.MAX_VISION_IMAGE_BYTES,
    }),
    null,
  );

  assert.equal(vision.visionSourceLabel("camera"), "CAMERA");
  assert.equal(vision.visionSourceLabel("screen"), "SCREEN");
});

test("SOUL helpers default, normalize, and summarize presets", async () => {
  const vision = await jiti.import("../lib/vision.ts");

  assert.deepEqual(vision.DEFAULT_SOUL_PRESET, {
    personality: "friendly",
    tone: "warm",
    language: "auto",
    is_custom: false,
    updated_at: null,
  });
  assert.deepEqual(vision.normalizeSoulPreset(null), vision.DEFAULT_SOUL_PRESET);
  assert.deepEqual(
    vision.normalizeSoulPreset({
      personality: "focused",
      tone: "direct",
      language: "bn-BD",
      is_custom: true,
      updated_at: "2026-12-13T00:00:00Z",
    }),
    {
      personality: "focused",
      tone: "direct",
      language: "bn-BD",
      is_custom: true,
      updated_at: "2026-12-13T00:00:00Z",
    },
  );
  // Invalid values fall back to the defaults instead of leaking through.
  assert.deepEqual(
    vision.normalizeSoulPreset({ personality: "chaotic", tone: 42, language: "fr-FR" }),
    vision.DEFAULT_SOUL_PRESET,
  );
  assert.equal(
    vision.soulPresetSummary({
      personality: "calm",
      tone: "warm",
      language: "en-US",
      is_custom: true,
      updated_at: null,
    }),
    "calm · warm · English (EN-US)",
  );
  assert.equal(vision.soulLanguageLabel("bn-BD"), "বাংলা (BN-BD)");
  assert.equal(vision.soulLanguageLabel("auto"), "Auto");
});

test("briefing summarizers de-duplicate headlines and tasks", async () => {
  const vision = await jiti.import("../lib/vision.ts");

  const headlines = vision.summarizeHeadlines({
    items: [
      { title: "One", url: "https://example.com/1", source: "BBC News" },
      { title: "One", url: "https://example.com/dup", source: "BBC News" },
      { title: "", url: "https://example.com/empty", source: "RSS" },
      { title: "Two", url: "", source: "" },
      "not-a-record",
    ],
  });
  assert.deepEqual(headlines, [
    { title: "One", url: "https://example.com/1", source: "BBC News" },
    { title: "Two", url: "", source: "RSS" },
  ]);
  assert.deepEqual(vision.summarizeHeadlines(null), []);
  assert.deepEqual(vision.summarizeHeadlines({ items: "nope" }), []);

  const tasks = vision.summarizeTodayTasks([
    { id: "a", title: "Due task", priority: "high", overdue: false },
    { id: "a", title: "Duplicate id", priority: "low", overdue: false },
    { id: "b", title: "Late task", priority: "medium", overdue: true },
    { title: "No id task" },
  ]);
  assert.deepEqual(tasks, [
    { id: "a", title: "Due task", priority: "high", overdue: false },
    { id: "b", title: "Late task", priority: "medium", overdue: true },
    { id: "No id task", title: "No id task", priority: "medium", overdue: false },
  ]);
  assert.deepEqual(vision.summarizeTodayTasks({}), []);
});

test("vision controls and briefing cards render consent-gated controls", async () => {
  const { VisionControls } = await jiti.import(
    "../components/jarvis/vision-controls.tsx",
  );
  const visionHtml = renderToStaticMarkup(React.createElement(VisionControls));
  assert.match(visionHtml, /LIVE VISION/);
  assert.match(visionHtml, /LIVE CAMERA/);
  assert.match(visionHtml, /SHARE SCREEN/);
  assert.match(visionHtml, /FRONT/);
  assert.match(visionHtml, /BACK/);
  assert.match(visionHtml, /Look &amp; Analyze/);
  assert.match(visionHtml, />Stop</);

  const briefing = await jiti.import("../components/jarvis/jarvis-briefing.tsx");
  const soulHtml = renderToStaticMarkup(React.createElement(briefing.SoulCard));
  assert.match(soulHtml, /SOUL/);
  assert.match(soulHtml, /PERSONALITY/);
  assert.match(soulHtml, /REPLY LANGUAGE/);
  assert.match(soulHtml, /Save SOUL/);

  const headlinesHtml = renderToStaticMarkup(React.createElement(briefing.HeadlinesCard));
  assert.match(headlinesHtml, /TODAY HEADLINES/);

  const tasksHtml = renderToStaticMarkup(React.createElement(briefing.TodayTasksCard));
  assert.match(tasksHtml, /TODAY TASKS/);
});
