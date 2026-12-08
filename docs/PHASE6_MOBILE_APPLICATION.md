# NEXORA — Phase 6 Mobile Application

**Date:** 2026-12-09 · **Status:** PWA `COMPLETE` (functional mobile client); native Expo/React Native `NOT IMPLEMENTED` (deliberate)

## Decision: PWA first (and only mobile render for Phase 6)

The existing Next.js app is fully responsive (mobile layouts, touch targets, bottom
chrome in the app shell). Phase 6 makes it an **installable PWA** hitting the same
central backend — one identity, one memory, one permission system, zero divergent data:

- `app/manifest.ts` — Next 16 `MetadataRoute.Manifest`: name/short_name, `display: standalone`,
  theme/background `#0b0f14`, SVG icon (any + maskable), `start_url: /dashboard`.
  Build emits `○ /manifest.webmanifest` (verified in production build output).
- `public/sw.js` — versioned service worker (`nexora-v1`): cache-first for `_next/static`
  + icon, network-first navigations with `/offline` fallback. **API traffic is never cached**
  (personal data stays server-side; offline shell makes that explicit).
- `app/offline/page.tsx` — honest offline screen (“nothing was changed while offline”).
- `components/pwa-register.tsx` — registers the SW in production only.
- Root `layout.tsx` — `viewport` export (device-width, themeColor) per Next 16 docs.

## Feature coverage on mobile (same backend routes)

Auth (login/TOTP), dashboard, chat (+ voice input where the mobile browser supports
Web Speech), approvals (reauth), memory, all 15 life modules, projects, workflows,
integrations, AI Models, devices, notifications (in-app center + preferences).
Voice on mobile depends on browser Web Speech support (Chrome Android yes; iOS Safari
partial) — typing always works; server STT/TTS endpoints exist for later wiring.

## Install

Android/Chrome: browser menu → *Install app* (or Add to Home screen). Desktop Chrome/Edge
likewise. iOS Safari: Share → Add to Home Screen (standalone shell; push limitations apply).

## Explicitly not implemented

- Native Expo/React Native app — would duplicate the entire UI for marginal gain on a
  single-owner, resource-constrained project. Revisit only if store presence is required.
- Web Push (VAPID) — notification *preferences/deliveries* are modelled server-side;
  push subscription + sending needs a public HTTPS origin + owner opt-in per device.
  In-app notifications (the centre) work today on every surface.
- Background sync — offline is read-shell only by design (no divergent writes).

## Verification

Frontend tests assert manifest/SW/offline/viewport wiring (`tests/phase6.test.mjs`);
production build lists `/manifest.webmanifest` + `/offline` routes; typecheck clean.
Real-device install + Web-Speech-on-device were not exercised in this environment
(`NOT VERIFIED` on physical hardware).
