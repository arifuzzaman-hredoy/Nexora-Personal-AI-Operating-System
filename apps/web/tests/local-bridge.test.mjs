import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createJiti } from "jiti";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");
const jiti = createJiti(import.meta.url, { alias: { "@": webRoot } });

const bridge = await jiti.import("../lib/local-bridge.ts");
const { parseLocalCommand } = bridge;

test("local bridge parser: opens Windows apps deterministically", () => {
  assert.deepEqual(parseLocalCommand("open notepad")?.action, {
    type: "open_app",
    name: "notepad",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("notepad kholo")?.action, {
    type: "open_app",
    name: "notepad",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("WhatsApp open koro")?.action, {
    type: "open_app",
    name: "whatsapp",
    target: "desktop",
  });
});

test("local bridge parser: desktop-first apps and explicit domains", () => {
  // Bare app names are desktop-first (installed app, web only as fallback).
  assert.deepEqual(parseLocalCommand("facebook open koro")?.action, {
    type: "open_app",
    name: "facebook",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("ইউটিউব খোলো")?.action, {
    type: "open_app",
    name: "youtube",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("open github.com")?.action, {
    type: "open_url",
    url: "https://github.com",
  });
});

test("local bridge parser: explicit web intent skips the desktop app", () => {
  assert.deepEqual(parseLocalCommand("WhatsApp web open koro")?.action, {
    type: "open_url",
    url: "https://web.whatsapp.com",
  });
  assert.deepEqual(parseLocalCommand("Facebook web-e open koro")?.action, {
    type: "open_url",
    url: "https://facebook.com",
  });
  assert.deepEqual(parseLocalCommand("open youtube in chrome")?.action, {
    type: "open_url",
    url: "https://www.youtube.com",
  });
  assert.deepEqual(parseLocalCommand("ইউটিউব ব্রাউজারে খোলো")?.action, {
    type: "open_url",
    url: "https://www.youtube.com",
  });
});

test("local bridge parser: any installed app by name (dynamic)", () => {
  assert.deepEqual(parseLocalCommand("Open Docker Desktop")?.action, {
    type: "open_app",
    name: "docker desktop",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("Cursor kholo")?.action, {
    type: "open_app",
    name: "cursor",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("VLC chalu koro")?.action, {
    type: "open_app",
    name: "vlc",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("open figma in chrome")?.action, {
    type: "open_url",
    url: "https://www.figma.com",
  });
  assert.equal(parseLocalCommand("open the pod bay doors"), null);
});

test("local bridge parser: typos and natural Bangla dispatch desktop-first", () => {
  assert.deepEqual(parseLocalCommand("file manager oprn")?.action, {
    type: "open_app",
    name: "explorer",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("oprn telegram")?.action, {
    type: "open_app",
    name: "telegram",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("টেলিগ্রাম ডেস্কটপ খুলে দাও")?.action, {
    type: "open_app",
    name: "telegram",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("একটু ডিসকর্ড খুলে দাও")?.action, {
    type: "open_app",
    name: "discord",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("ফাইল ম্যানেজার চালু করো")?.action, {
    type: "open_app",
    name: "explorer",
    target: "desktop",
  });
});

test("local bridge parser: YouTube search extracts the query", () => {
  const command = parseLocalCommand("youtube e Believer song search koro");
  assert.equal(command?.action.type, "youtube_search");
  assert.match(command?.action.query ?? "", /^believer$/i);
  assert.match(command?.confirmation ?? "", /believer/i);
});

test("local bridge parser: WhatsApp sends require the contact/message pair", () => {
  const english = parseLocalCommand("send hello bro to Rahim on whatsapp");
  assert.equal(english?.action.type, "whatsapp_message");
  assert.equal(english?.action.contact, "Rahim");
  assert.equal(english?.action.message, "hello bro");
  assert.equal(english?.action.confirm, true);

  const banglish = parseLocalCommand("whatsapp e Rahim ke hello pathao");
  assert.equal(banglish?.action.type, "whatsapp_message");
  assert.equal(banglish?.action.contact, "Rahim");
  assert.equal(banglish?.action.message, "hello");
});

test("local bridge parser: alias variants normalize before matching", () => {
  assert.deepEqual(parseLocalCommand("open my what's app")?.action, {
    type: "open_app",
    name: "whatsapp",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("what's app open koro")?.action, {
    type: "open_app",
    name: "whatsapp",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("whats app open koro")?.action, {
    type: "open_app",
    name: "whatsapp",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("whats app")?.action, {
    type: "open_app",
    name: "whatsapp",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("you tube")?.action, {
    type: "open_app",
    name: "youtube",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("open you tube")?.action, {
    type: "open_app",
    name: "youtube",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("open face book")?.action, {
    type: "open_app",
    name: "facebook",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("হোয়াটসঅ্যাপ খোলো")?.action, {
    type: "open_app",
    name: "whatsapp",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("ইউটিউব খোলো")?.action, {
    type: "open_app",
    name: "youtube",
    target: "desktop",
  });
  assert.deepEqual(parseLocalCommand("ফেসবুক খোলো")?.action, {
    type: "open_app",
    name: "facebook",
    target: "desktop",
  });
});

test("local bridge parser: Bangla WhatsApp message uses attached postposition", () => {
  const bangla = parseLocalCommand("হোয়াটসঅ্যাপে রহিমকে হ্যালো পাঠাও");
  assert.equal(bangla?.action.type, "whatsapp_message");
  assert.equal(bangla?.action.contact, "রহিম");
  assert.equal(bangla?.action.message, "হ্যালো");
});

test("local bridge parser: informational questions never dispatch", () => {
  for (const text of [
    "what is docker?",
    "tell me about WhatsApp",
    "explain how YouTube recommendations work",
    "what's app development",
    "how to open chrome",
    "কিভাবে ফেসবুক কাজ করে",
    "কিভাবে ইউটিউব খোলো",
  ]) {
    assert.equal(parseLocalCommand(text), null, text);
  }
});

test("local bridge parser: negated commands never dispatch", () => {
  for (const text of [
    "don't open facebook",
    "do not open youtube",
    "open facebook na",
    "facebook open koro na",
    "whatsapp kholona",
    "ফেসবুক খোলো না",
  ]) {
    assert.equal(parseLocalCommand(text), null, text);
  }
});

test("local bridge parser: unknown or unsupported text falls through", () => {
  assert.equal(parseLocalCommand("hello there"), null);
  assert.equal(parseLocalCommand(""), null);
  assert.equal(parseLocalCommand("x".repeat(501)), null);
});
