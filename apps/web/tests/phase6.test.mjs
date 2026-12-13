import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");
const read = (rel) => readFileSync(path.join(webRoot, rel), "utf8");

test("PWA manifest + service worker + offline shell exist (mobile surface)", () => {
  const manifest = read("app/manifest.ts");
  assert.match(manifest, /MetadataRoute\.Manifest/);
  assert.match(manifest, /display: "standalone"/);
  const sw = read("public/sw.js");
  assert.match(sw, /nexora-v1/);
  assert.match(sw, /\/api\//); // explicitly never caches API data
  assert.match(sw, /OFFLINE_URL/);
  assert.ok(existsSync(path.join(webRoot, "public/icon.svg")));
  assert.match(read("app/offline/page.tsx"), /offline/i);
  assert.match(read("components/pwa-register.tsx"), /serviceWorker.*register/);
  assert.match(read("app/layout.tsx"), /viewport/);
  assert.match(read("app/layout.tsx"), /PwaRegister/);
});

test("microphone and camera are same-origin only for explicit capture (never ambient)", () => {
  const config = read("next.config.ts");
  assert.match(config, /microphone=\(self\)/);
  // Step 4: camera is same-origin only for the explicit LIVE CAMERA control.
  assert.match(config, /camera=\(self\)/);
  const voice = read("components/chat/voice-controls.tsx");
  assert.match(voice, /SpeechRecognition/);
  assert.match(voice, /Listening/);
  assert.match(voice, /click to stop/i);
  // Continuous listening is allowed ONLY behind the explicit wake-word toggle
  // with a visible recording indicator and a custom phrase.
  assert.match(voice, /wakeMode/);
  assert.match(voice, /Wake word/);
  assert.match(voice, /recognition\.continuous = true/);
  assert.match(voice, /Wake phrase detected/);
});

test("Phase 6 pages + navigation exist", () => {
  for (const route of ["ai-models", "devices", "observability"]) {
    assert.ok(read(`app/(app)/${route}/page.tsx`).length > 50, `route ${route}`);
  }
  const shell = read("components/app-shell.tsx") + read("lib/navigation.ts");
  for (const label of ["AI Models", "Devices", "Observability"]) {
    assert.ok(shell.includes(`"${label}"`), `missing nav: ${label}`);
  }
});

test("AI Models UI surfaces free-only lock + verify + benchmarks (no secret exposure)", () => {
  const source = read("components/ai-models.tsx");
  assert.match(source, /FREE-ONLY ON|Free-only policy/);
  assert.match(source, /PAID|paid/i);
  assert.match(source, /\/verify/);
  assert.match(source, /\/benchmark/);
  assert.match(source, /\/ai\/agent-models\//);
  assert.match(source, /never returned/i);
  assert.ok(!source.includes("dangerouslySetInnerHTML"));
});

test("Telegram linking UI requires codes; approvals stay web-only", () => {
  const source = read("components/integration-management.tsx");
  assert.match(source, /\/integrations\/telegram\/link-code/);
  assert.match(source, /re-authentication/i);
  assert.match(source, /\/link \{linkCode\}/);
});

test("notification preferences expose quiet hours + deliveries", () => {
  const source = read("components/notification-preferences.tsx");
  assert.match(source, /Quiet hours/);
  assert.match(source, /\/deliveries\/run/);
  assert.match(source, /blocked/i);
});
