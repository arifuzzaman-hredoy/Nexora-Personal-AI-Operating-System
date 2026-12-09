# iOS Readiness — Capacitor (Requires macOS)

**Date:** 2026-12-09 · **Status:** documented readiness only — nothing iOS was
built or tested in this environment (Windows host, no macOS/Xcode).

## What carries over unchanged

- Same Capacitor project (`apps/mobile-capacitor`): the generated iOS project
  (`npx cap add ios`, macOS-only CLI step) uses the same
  `capacitor.config.json` — `server.url=https://nexora.oxytumzone.com`,
  `cleartext=false`, app id `app.nexora.mobile`.
- Auth: WebView session cookies on the HTTPS origin (same as Android/web);
  no native token storage in the shell.
- Voice: the web app's browser speech controls (explicit tap-to-talk,
  visible indicator). WKWebView speech support follows the web build.
- Push: **not wired** — APNs requires an Apple developer account, push
  certificates/keys, and a backend push sender. Deliberately out of scope
  until the owner authorizes it.

## What an owner/Mac session must do

1. Install Xcode (current) + CocoaPods on macOS.
2. `cd apps/mobile-capacitor && npm install && npx cap add ios && npx cap sync ios`
3. `npx cap open ios` → set the signing **Team** (paid Apple Developer
   Program required for device distribution/TestFlight; free provisioning
   limits device installs to 7 days).
4. Add `NSMicrophoneUsageDescription` / `NSSpeechRecognitionUsageDescription`
   strings only when voice is exercised in-app (matches the web app's
   explicit-permission behaviour; no background recording).
5. Archive/run on a real device to verify session persistence and speech.

## Explicit non-claims

No iOS binary exists, no App Store submission was made, and no Apple
credentials were created or requested. Until a Mac session completes the
steps above, the installable **PWA** remains the iOS-accessible surface
(Add to Home Screen), which already provides icon, standalone display and
offline shell.
