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

test("Jarvis visual modes default to ORB and expose MALE/FEMALE/ORB", async () => {
  const jarvis = await jiti.import("../lib/jarvis.ts");
  assert.deepEqual(jarvis.JARVIS_VISUAL_MODES, ["male", "female", "orb"]);
  assert.equal(jarvis.JARVIS_DEFAULT_VISUAL_MODE, "orb");
  assert.equal(jarvis.visualModeLabel("orb"), "ORB");
  assert.equal(jarvis.visualModeLabel("female"), "FEMALE");
  assert.deepEqual(
    jarvis.JARVIS_TABS.map((tab) => tab.label),
    ["AUDIO LOG", "VOICE INPUT", "DETAILED LOGS"],
  );
  assert.deepEqual(jarvis.JARVIS_NODE_ORDER, ["memory", "skills", "pc", "pattern"]);
});

test("HUD status reflects terminate and autonomy pause", async () => {
  const jarvis = await jiti.import("../lib/jarvis.ts");
  assert.equal(jarvis.hudStatusLabel(false, false), "SYSTEM ACTIVE");
  assert.equal(jarvis.hudStatusLabel(true, false), "TERMINATED / PAUSED");
  assert.equal(jarvis.hudStatusLabel(false, true), "TERMINATED / PAUSED");
  assert.equal(jarvis.hudStatusLabel(true, true), "TERMINATED / PAUSED");
});

test("module nodes summarize memory, skills, PC, and pattern APIs", async () => {
  const jarvis = await jiti.import("../lib/jarvis.ts");

  const memory = jarvis.summarizeMemoryNode({
    total: 5,
    confirmed: 4,
    open_conflicts: 1,
  });
  assert.equal(memory.metric, "5 items");
  assert.equal(memory.detail, "1 open conflict");
  assert.equal(memory.status, "degraded");
  assert.equal(jarvis.summarizeMemoryNode(null).status, "offline");

  const skills = jarvis.summarizeSkillsNode([{}, {}, {}], { ready: true });
  assert.equal(skills.metric, "3 capabilities");
  assert.equal(skills.detail, "core ready");
  assert.equal(skills.status, "online");
  assert.equal(
    jarvis.summarizeSkillsNode([{}], { ready: false }).status,
    "degraded",
  );
  assert.equal(jarvis.summarizeSkillsNode(null, null).status, "offline");

  const pausedPc = jarvis.summarizeComputerNode({
    enabled: true,
    autonomy_paused: true,
    providers: { desktop: { available: true }, missing: { available: false } },
  });
  assert.equal(pausedPc.metric, "1 providers");
  assert.equal(pausedPc.detail, "Autonomy paused");
  assert.equal(pausedPc.status, "degraded");
  assert.equal(
    jarvis.summarizeComputerNode({ enabled: false }).detail,
    "Computer control is off",
  );
  assert.equal(jarvis.summarizeComputerNode(undefined).status, "offline");

  const pattern = jarvis.summarizePatternNode([
    { status: "running" },
    { status: "done" },
  ]);
  assert.equal(pattern.metric, "2 recent");
  assert.equal(pattern.detail, "1 active run");
  assert.equal(pattern.status, "online");
  assert.equal(jarvis.summarizePatternNode(null).status, "offline");
  assert.equal(jarvis.nodeStatusLabel("online"), "ONLINE");
  assert.equal(jarvis.nodeTone("online"), "ok");
  assert.equal(jarvis.nodeTone("degraded"), "warn");
  assert.equal(jarvis.nodeTone("offline"), "danger");
});

test("audio level is clamped and drive a deterministic pulse", async () => {
  const jarvis = await jiti.import("../lib/jarvis.ts");
  assert.equal(jarvis.clampAudioLevel(-2), 0);
  assert.equal(jarvis.clampAudioLevel(2), 1);
  assert.equal(jarvis.clampAudioLevel(Number.NaN), 0);
  assert.equal(jarvis.clampAudioLevel(0.42), 0.42);

  const quiet = jarvis.orbPulseMultiplier(0, "idle", 0);
  const loud = jarvis.orbPulseMultiplier(1, "speaking", 0);
  assert.equal(quiet, 1.02);
  assert.ok(loud > quiet);
  assert.ok(jarvis.orbPulseMultiplier(0.5, "listening", 1) > 1);
});

test("log entries format, filter, and cap correctly", async () => {
  const jarvis = await jiti.import("../lib/jarvis.ts");
  const at = 1700000000000;
  assert.equal(jarvis.formatClock(at), "22:13:20");

  const voice = jarvis.createJarvisLogEntry("voice", "নমস্কার", at, "bn-BD");
  assert.match(voice.id, /^[a-z0-9-]+$/);
  assert.equal(
    jarvis.formatLogLine(voice),
    "[22:13:20] VOICE নমস্কার :: bn-BD",
  );

  const audio = jarvis.createJarvisLogEntry("audio", "Voice state -> IDLE", at);
  const tool = jarvis.createJarvisLogEntry("tool", "fs.read -> ok", at);
  const error = jarvis.createJarvisLogEntry("error", "boom", at);
  const entries = [voice, audio, tool, error];

  assert.deepEqual(
    jarvis.filterJarvisLogs(entries, "voice").map((entry) => entry.kind),
    ["voice"],
  );
  assert.deepEqual(
    jarvis.filterJarvisLogs(entries, "audio").map((entry) => entry.kind),
    ["voice", "audio"],
  );
  assert.equal(jarvis.filterJarvisLogs(entries, "detailed").length, 4);

  let capped = [];
  for (let index = 0; index < 5; index += 1) {
    capped = jarvis.appendJarvisLog(
      capped,
      jarvis.createJarvisLogEntry("system", `tick ${index}`, at + index),
      3,
    );
  }
  assert.equal(capped.length, 3);
  assert.equal(capped[2].message, "tick 4");
});

test("SSE events become compact HUD log lines", async () => {
  const jarvis = await jiti.import("../lib/jarvis.ts");

  assert.deepEqual(
    jarvis.summarizeSseEvent("run_started", { run_id: "run-1" }),
    { kind: "sse", message: "Run started", detail: "run-1" },
  );
  assert.deepEqual(
    jarvis.summarizeSseEvent("step", {
      kind: "tool",
      tool: "fs.read",
      status: "ok",
      level: 1,
      duration_ms: 12,
    }),
    { kind: "tool", message: "fs.read -> ok", detail: "L1 · 12 ms" },
  );
  assert.equal(
    jarvis.summarizeSseEvent("step", { kind: "verify", citations: 3 }).detail,
    "3 citations",
  );
  assert.deepEqual(
    jarvis.summarizeSseEvent("proposal", {
      tool: "write_file",
      level: 3,
      risk: "high",
    }),
    {
      kind: "approval",
      message: "write_file awaits approval",
      detail: "L3 · high",
    },
  );
  assert.equal(jarvis.summarizeSseEvent("token", { text: "hi" }), null);
  assert.equal(
    jarvis.summarizeSseEvent("error", { message: "nope", code: "E_FAIL" }).kind,
    "error",
  );
  assert.equal(
    jarvis.summarizeSseEvent("done", { status: "completed" }).detail,
    "completed",
  );
});

test("Jarvis HUD canvas renders a headless-safe status frame", async () => {
  const { JarvisHudCanvas } = await jiti.import(
    "../components/jarvis/jarvis-hud-canvas.tsx",
  );
  const baseProps = {
    audioLevelRef: { current: 0.45 },
    voiceState: "listening",
    visualMode: "orb",
    onVisualModeChange: () => {},
    onTerminate: () => {},
  };

  const active = renderToStaticMarkup(
    React.createElement(JarvisHudCanvas, {
      ...baseProps,
      autonomyPaused: false,
      terminated: false,
    }),
  );
  assert.match(active, /SYSTEM ACTIVE/);
  assert.match(active, /TERMINATE/);
  assert.match(active, /data-jarvis-renderer="webgl"/);
  assert.match(active, /data-jarvis-renderer="canvas2d"/);
  assert.match(active, /MALE/);
  assert.match(active, /FEMALE/);
  assert.match(active, /ORB/);
  assert.match(active, /45%/);
  assert.doesNotMatch(active, /TERMINATED/);

  // Perf audit: audio level must travel by ref, never by React state, or
  // every analyser tick re-renders the whole HUD tree.
  const hudSource = read("components/jarvis/jarvis-hud.tsx");
  assert.match(hudSource, /voiceLevelRef/);
  assert.match(hudSource, /audioLevelRef=\{voiceLevelRef\}/);
  assert.doesNotMatch(hudSource, /setVoiceLevel/);
  const canvasSource = read("components/jarvis/jarvis-hud-canvas.tsx");
  assert.match(canvasSource, /audioLevelRef/);
  assert.doesNotMatch(canvasSource, /audioLevel=/);

  const paused = renderToStaticMarkup(
    React.createElement(JarvisHudCanvas, {
      ...baseProps,
      audioLevelRef: { current: 0 },
      voiceState: "idle",
      autonomyPaused: true,
      terminated: true,
    }),
  );
  assert.match(paused, /TERMINATED \/ PAUSED/);
  assert.match(paused, /disabled/);
  assert.doesNotMatch(paused, /NaN|undefined%/);
});

test("Jarvis HUD workspace renders nodes, tabs, modes, and approvals", async () => {
  const { JarvisHud } = await jiti.import("../components/jarvis/jarvis-hud.tsx");
  const html = renderToStaticMarkup(
    React.createElement(JarvisHud, {
      mode: "balanced",
      initialAutonomyPaused: false,
    }),
  );

  assert.match(html, /Jarvis HUD/);
  assert.match(html, /MODULE NODES/);
  assert.match(html, /MEMORY/);
  assert.match(html, /SKILLS/);
  assert.match(html, /PATTERN/);
  assert.match(html, /AUDIO LOG/);
  assert.match(html, /VOICE INPUT/);
  assert.match(html, /DETAILED LOGS/);
  assert.match(html, /PENDING APPROVALS/);
  assert.match(html, /Voice input/);
  assert.match(html, /SYSTEM ACTIVE/);
  assert.match(html, /Message via WEB context/);
  assert.doesNotMatch(html, /NaN/);
});

test("Jarvis route, navigation, and terminate wiring exist", () => {
  assert.ok(existsSync(path.join(webRoot, "app/(app)/jarvis/page.tsx")));
  for (const rel of [
    "app/(app)/jarvis/page.tsx",
    "components/jarvis/jarvis-hud.tsx",
    "components/jarvis/jarvis-hud-canvas.tsx",
    "lib/jarvis.ts",
  ]) {
    assert.ok(read(rel).length > 100, `too small: ${rel}`);
  }

  const page = read("app/(app)/jarvis/page.tsx");
  assert.match(page, /getServerSession/);
  assert.match(page, /redirect\("\/login"\)/);
  assert.match(page, /autonomy_paused/);

  const shell = read("components/app-shell.tsx") + read("lib/navigation.ts");
  assert.match(shell, /href: "\/jarvis", label: "Jarvis HUD"/);

  const canvas = read("components/jarvis/jarvis-hud-canvas.tsx");
  assert.match(canvas, /await import\("three"\)/);
  assert.match(canvas, /getContext\("webgl2"\)/);
  assert.match(canvas, /2D CANVAS FALLBACK/);
  assert.match(canvas, /requestAnimationFrame/);
  assert.match(canvas, /cancelAnimationFrame/);
  assert.match(canvas, /ResizeObserver/);

  const hud = read("components/jarvis/jarvis-hud.tsx");
  assert.match(hud, /\/api\/v1\/computer\/emergency-stop/);
  assert.match(hud, /\/api\/v1\/settings\/autonomy\/pause/);
  assert.match(hud, /\/api\/v1\/runs\/\$\{runId\}\/cancel/);
  assert.match(hud, /\/api\/v1\/chat\/stream/);
  assert.match(hud, /\/api\/v1\/auth\/reauth/);
  assert.match(hud, /stopSignal=\{stopSignal\}/);
  assert.match(hud, /onLiveTranscript=\{handleLiveTranscript\}/);
  assert.match(hud, /aria-label="Jarvis 3D audio-reactive viewport"|JarvisHudCanvas/);

  const voice = read("components/chat/voice-controls.tsx");
  assert.match(voice, /stopSignal\?: number/);
  assert.match(voice, /onLiveTranscript\?:/);
  assert.match(voice, /stopSignalRef/);
});
