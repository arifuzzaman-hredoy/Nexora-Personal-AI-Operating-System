# Android Build — Capacitor Shell (Source Ready, APK Blocked on SDK)

**Date:** 2026-12-09 · **Project:** `apps/mobile-capacitor` (Capacitor 7)

The full evaluation, configuration and step-by-step build instructions live in
`apps/mobile-capacitor/README.md` (single source of truth). Summary of the
verified state:

## Done

- Source scaffold committed: `capacitor.config.json`
  (`server.url=https://nexora.oxytumzone.com`, `cleartext=false`),
  `package.json` (Capacitor 7 core/android/cli), generated `android/`
  Gradle project (352 KB source), `web-dist` placeholder.
- `npm install` + `npx cap add android` + `npx cap sync android` executed
  successfully on this machine (Node 22).
- Generated `AndroidManifest.xml` requests **only** `INTERNET` — no storage,
  contacts, location, or microphone permissions. (`RECORD_AUDIO` should be
  added deliberately only when in-app voice is exercised.)
- Architecture decision recorded: Capacitor remote-URL shell over the
  existing Next.js app (React Native rewrite and Tauri-mobile rejected —
  see README table). Auth = WebView session cookies on the HTTPS origin;
  no tokens stored by the shell.

## Blocked (exact requirements)

- **Android SDK not installed** on this machine (no
  `%LOCALAPPDATA%\Android\Sdk`, `ANDROID_HOME` unset; JDK 17 *is* present).
  Therefore **no APK was built** — not claimed otherwise.
- To build: install Android Studio or standalone cmdline-tools
  (platform-tools + platform + build-tools, several GB), then
  `cd apps/mobile-capacitor && npm install && npx cap sync android`, then
  `cd android && gradlew assembleDebug`
  (output `app/build/outputs/apk/debug/app-debug.apk`), or open in Android
  Studio with `npx cap open android`.
- Release signing requires the owner's keystore (never commit it). No Play
  Store publication without explicit owner authorization and paid developer
  account (owner decision).
