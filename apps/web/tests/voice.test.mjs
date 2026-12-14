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
const read = (rel) => readFileSync(path.join(webRoot, rel), "utf8");

const jiti = createJiti(import.meta.url, {
  alias: { "@": webRoot },
  jsx: true,
});
globalThis.React = React;

test("voice language helpers map Bangla, English and auto correctly", async () => {
  const voice = await jiti.import("../lib/voice.ts");
  assert.equal(voice.normalizeVoiceLanguage("bn-BD"), "bn-BD");
  assert.equal(voice.normalizeVoiceLanguage("english"), "en-US");
  assert.equal(voice.normalizeVoiceLanguage("fr-FR"), "auto");
  assert.equal(voice.whisperLanguage("auto"), null);
  assert.equal(voice.whisperLanguage("bn-BD"), "bn");
  assert.equal(voice.whisperLanguage("en-US"), "en");
  assert.equal(voice.resolveServerLanguage("auto", "আমি ভালো আছি"), "bn-BD");
  assert.equal(voice.resolveServerLanguage("auto", "Hello there"), "en-US");
  assert.equal(voice.resolveServerLanguage("en-US", "আমি"), "en-US");
  assert.equal(voice.speechRecognitionLanguage("auto", "bn-BD"), "bn-BD");
  assert.equal(voice.speechRecognitionLanguage("auto", "en_GB"), "en-US");
  assert.equal(voice.speechRecognitionLanguage("auto", "fr-FR"), "en-US");
});

test("voice engine selection degrades to the browser without server STT", async () => {
  const voice = await jiti.import("../lib/voice.ts");
  assert.equal(voice.pickVoiceEngine("auto", true), "server");
  assert.equal(voice.pickVoiceEngine("auto", false), "browser");
  assert.equal(voice.pickVoiceEngine("server", true), "server");
  assert.equal(voice.pickVoiceEngine("server", false), "browser");
  assert.equal(voice.pickVoiceEngine("browser", true), "browser");
  assert.equal(voice.voiceStateLabel("listening"), "LISTENING");
  assert.equal(voice.voiceStateLabel("thinking"), "THINKING");
  assert.equal(voice.voiceStateLabel("speaking"), "SPEAKING");
  assert.equal(voice.voiceStateLabel("idle"), "IDLE");
});

test("speech text strips markdown and code before TTS", async () => {
  const voice = await jiti.import("../lib/voice.ts");
  assert.equal(voice.toSpeechText("Hello **world**"), "Hello world");
  assert.equal(voice.toSpeechText("Use `code` now"), "Use code now");
  assert.match(voice.toSpeechText("```js\nsecret()\n```Done"), /Code block omitted/);
  assert.match(voice.toSpeechText("[Docs](https://example.com) are here"), /Docs are here/);
});

test("voice controls wire server STT/TTS, conversation mode and HUD hooks", () => {
  const source = read("components/chat/voice-controls.tsx");
  assert.match(source, /MediaRecorder/);
  assert.match(source, /\/api\/v1\/voice\/transcribe/);
  assert.match(source, /\/api\/v1\/voice\/synthesize/);
  assert.match(source, /createAnalyser/);
  assert.match(source, /onAudioLevel/);
  assert.match(source, /onVoiceState/);
  assert.match(source, /VOICE \/ AGENT/);
  assert.match(source, /interruptToken/);
  assert.match(source, /stopEverything/);
  assert.match(source, />\s*STOP\s*</);

  const helper = read("lib/voice.ts");
  assert.match(helper, /LISTENING/);
  assert.match(helper, /THINKING/);
  assert.match(helper, /SPEAKING/);
});

test("streaming sentence splitter releases complete sentences only", async () => {
  const voice = await jiti.import("../lib/voice.ts");

  const first = voice.takeSpeakableSentences("Hello world. This is still streaming");
  assert.deepEqual(
    first.sentences.map((s) => s.text),
    ["Hello world."],
  );
  assert.equal(first.rest, " This is still streaming");

  const bangla = voice.takeSpeakableSentences("হ্যালো বিশ্ব। দ্বিতীয় বাক্য!");
  assert.deepEqual(
    bangla.sentences.map((s) => s.text),
    ["হ্যালো বিশ্ব।", "দ্বিতীয় বাক্য!"],
  );
  assert.equal(bangla.rest, "");

  // Decimals are not sentence boundaries; partial tails stay buffered.
  const decimal = voice.takeSpeakableSentences("It costs 3.5 dollars");
  assert.deepEqual(decimal.sentences, []);
  assert.equal(decimal.rest, "It costs 3.5 dollars");

  const lines = voice.takeSpeakableSentences("First line\nSecond partial");
  assert.deepEqual(
    lines.sentences.map((s) => s.text),
    ["First line"],
  );

  // VoiceControls wires the live streaming text into the sentence queue.
  const source = read("components/chat/voice-controls.tsx");
  assert.match(source, /liveReplyText/);
  assert.match(source, /takeSpeakableSentences/);
  assert.match(source, /enqueueSentence/);
  // Barge-in: a listener stays armed while speaking; owner speech interrupts.
  assert.match(source, /startBargeInListener/);
  assert.match(source, /bargeIn\(/);
  assert.match(source, /normalizeForEcho/);
  // Auto engine prefers instant browser recognition/synthesis.
  assert.match(source, /engineRef\.current === "auto" && getRecognitionCtor\(\)/);
  // Local-first natural TTS: the paired bridge speaks before cloud TTS.
  assert.match(source, /probeLocalBridge/);
  assert.match(source, /fetchLocalSpeech/);
  assert.match(source, /localBridgeRef\.current\?\.tts/);
  assert.match(source, /const naturalFirst =/);
});

test("voice mode auto-enables spoken replies and unlocks audio", () => {
  const source = read("components/chat/voice-controls.tsx");
  const toggle = source.match(/function toggleConversationMode\(\)[\s\S]*?\n  \}/)?.[0] ?? "";
  assert.match(toggle, /setSpeakEnabled\(true\)/);
  assert.match(toggle, /unlockAudioContext\(\)/);
  // Streaming sentence TTS must not stop just because the controls are
  // disabled while a reply is in flight.
  assert.doesNotMatch(source, /if \(!liveReplyText \|\| disabled\) return;/);
  assert.match(source, /if \(!liveReplyText\) return;/);
});

test("TTS falls back local -> cloud -> browser on the same sentence", () => {
  const source = read("components/chat/voice-controls.tsx");
  const fetchServer = source.match(/async function fetchServerSpeech[\s\S]*?\n  \}/)?.[0] ?? "";
  const localAt = fetchServer.indexOf("fetchLocalSpeech");
  const cloudAt = fetchServer.indexOf("/api/v1/voice/synthesize");
  assert.ok(localAt >= 0, "local bridge TTS is attempted");
  assert.ok(cloudAt > localAt, "cloud TTS follows a failed local attempt");
  // The cloud call is bounded so browser speechSynthesis can take over.
  assert.match(fetchServer, /AbortController/);
  assert.match(fetchServer, /12_000/);
  // Natural Edge audio is preferred unless the browser engine is explicit.
  assert.match(source, /engineRef\.current !== "browser"/);
  assert.match(source, /playBrowserSpeech\(text\)/);
});

test("voice controls server-render without browser globals", async () => {
  const { VoiceControls } = await jiti.import("../components/chat/voice-controls.tsx");
  const html = renderToStaticMarkup(
    React.createElement(VoiceControls, {
      onTranscript: () => undefined,
      lastReply: null,
    }),
  );
  assert.match(html, /VOICE \/ AGENT/);
  assert.match(html, /Voice engine/);
  assert.match(html, /Voice language/);
  assert.match(html, /Bangla/);
});
