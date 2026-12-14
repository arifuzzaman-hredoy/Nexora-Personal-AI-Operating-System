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
  // Self-echo protection: recognition is paused while speaking (no barge
  // listener competing with TTS), with a post-speech cooldown + echo filter.
  assert.doesNotMatch(source, /startBargeInListener/);
  assert.match(source, /isRecentlySpokenEcho/);
  assert.match(source, /transcriptOverlapsSpoken/);
  assert.match(source, /speechCooldownUntilRef/);
  assert.match(source, /echoCancellation:\s*true/);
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
  assert.match(source, /playBrowserSpeech\(text, gen\)/);
});

test("spoken-echo overlap detection catches self-hearing, not owner speech", async () => {
  const voice = await jiti.import("../lib/voice.ts");
  const spoken = "TikTok is now open on your PC. What else can I do?";
  // Exact/partial captures of our own TTS are echoes.
  assert.equal(voice.transcriptOverlapsSpoken("TikTok is now open on your PC", spoken), true);
  assert.equal(voice.transcriptOverlapsSpoken("tiktok is open on your pc", spoken), true);
  assert.equal(
    voice.transcriptOverlapsSpoken("TikTok is now open on your PC. What else can I do?", spoken),
    true,
  );
  // Genuinely new owner instructions are not echoes.
  assert.equal(voice.transcriptOverlapsSpoken("open Docker Desktop please", spoken), false);
  assert.equal(voice.transcriptOverlapsSpoken("what is the weather today", spoken), false);
  assert.equal(voice.transcriptOverlapsSpoken("hi", spoken), false);
  assert.equal(voice.POST_SPEECH_COOLDOWN_MS, 450);
  assert.equal(voice.ECHO_WINDOW_MS, 4000);
});

test("browser voice selection strictly honours locale and gender", async () => {
  const voice = await jiti.import("../lib/voice.ts");
  const voices = [
    { name: "Microsoft Guy", lang: "en-US" },
    { name: "Microsoft Aria", lang: "en-US" },
    { name: "Google UK English Female", lang: "en-GB" },
    { name: "Microsoft David", lang: "en-US" },
  ];
  assert.equal(voice.selectBrowserVoice(voices, "en-US", "female")?.name, "Microsoft Aria");
  assert.equal(voice.selectBrowserVoice(voices, "en-US", "male")?.name, "Microsoft Guy");
  // Only opposite-gender voices for the requested gender -> null (the caller
  // must fall back to gender-correct neural TTS, never the wrong OS voice).
  assert.equal(
    voice.selectBrowserVoice([{ name: "Microsoft Guy", lang: "en-US" }], "en-US", "female"),
    null,
  );
  // No Bangla voice installed -> null.
  assert.equal(voice.selectBrowserVoice(voices, "bn-BD", "female"), null);
  assert.equal(voice.browserVoiceGenderHint("Microsoft Jenny"), "female");
  assert.equal(voice.browserVoiceGenderHint("Microsoft David"), "male");
});

test("single-playback mutex: one shared element, generation claims, no overlap", () => {
  const source = read("components/chat/voice-controls.tsx");
  // One shared HTMLAudioElement drives all blob playback.
  assert.match(source, /audioElementRef/);
  assert.match(source, /ensureSharedAudioElement/);
  assert.match(source, /createMediaElementSource/);
  // Monotonic generation claimed before every sentence.
  assert.match(source, /playbackGenerationRef/);
  assert.match(source, /function beginPlaybackClaim/);
  // Before playing: cancel browser voices + pause/reset shared element.
  assert.match(source, /speechSynthesis\.cancel\(\)/);
  assert.match(source, /currentTime = 0/);
  // Fallbacks may only fire when nothing has actually started playing.
  assert.match(source, /!playbackStartedRef\.current/);
  // Recognition stays paused while speaking (no self-echo loop).
  assert.match(source, /voiceStateRef\.current === "speaking"\) return;/);
  // Escape is the quick interrupt hotkey.
  assert.match(source, /"Escape"/);
});

test("global hotkey toggles voice from any app; blur never pauses listening", () => {
  const source = read("components/chat/voice-controls.tsx");
  // Tauri global-shortcut event is listened for and toggles listening.
  assert.match(source, /nexora:toggle-voice/);
  assert.match(source, /@tauri-apps\/api\/event/);
  assert.match(source, /toggleListeningRef\.current\(\)/);
  // The mini HUD pill surfaces when the hotkey fires.
  assert.match(source, /hudVisible/);
  // VOICE / AGENT stays active when the window loses focus: no blur or
  // visibilitychange handlers may pause/stop recognition (cooldown + echo
  // filters still apply while speaking).
  assert.doesNotMatch(source, /addEventListener\(\s*["']blur["']/);
  assert.doesNotMatch(source, /addEventListener\(\s*["']visibilitychange["']/);
  assert.doesNotMatch(source, /document\.hidden/);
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
