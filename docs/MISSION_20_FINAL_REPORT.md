# MISSION 20 — MOBILE

**Status:** PARTIAL (navigation and shell hardening complete; build/voice/push blocked)
**Date:** 2026-12-10
**No commit, push or deploy.**

---

## 1. Objective

Make the mobile experience usable without changing the architecture: the PWA and
Capacitor shell load the deployed web app, so the highest-impact fix was **reaching
existing features**. Shell security defaults and the Java toolchain mismatch were
also corrected.

---

## 2. Audit findings (before)

| Finding | Impact |
|---|---|
| Sidebar hidden below `md`; mobile header had only theme + sign-out | Users could not navigate to chat, memory, tasks, approvals, etc. without typing URLs. |
| `NotificationCenter` only in the desktop sidebar | Approvals/notifications invisible on phones. |
| `android:allowBackup="true"` | WebView cookies/session data could enter OS/cloud backups. |
| Capacitor generated block requires Java 21; host has JDK 17 | Android build could not succeed even with an SDK. |
| `ANDROID_HOME` points to `G:\Android\Sdk`, which does not exist | Documented blocker persists in a different form. |
| Manifest had only `INTERNET` | No in-app voice; no microphone capability. |
| No APK/AAB, no `ios/` project, no push plugin | Shipping is not complete. |

---

## 3. What was implemented

### 3.1 Mobile navigation (highest impact)

`apps/web/components/app-shell.tsx`:
- hamburger button with `aria-expanded`/`aria-controls`;
- full navigation sheet (two-column grid, scrollable) containing every section plus
  `GlobalSearch`;
- sheet closes after navigation;
- `NotificationCenter` added to the mobile header;
- desktop sidebar unchanged.

### 3.2 Android shell hardening

- `android:allowBackup="false"` — WebView session data is no longer eligible for
  OS/cloud backup.
- `android:usesCleartextTraffic="false"` made explicit.
- `RECORD_AUDIO` declared with `android.hardware.microphone required=false` so
  microphone-less devices can still install; permission is requested only by a
  future user-initiated voice path (there is no background recording).
- `app/build.gradle` pins Java source/target **17** after the generated Capacitor
  block. AGP 8.7 supports 17; this removes the JDK 21 requirement on this host.

### 3.3 PWA (unchanged, verified)

- Standalone manifest, `/dashboard` start URL, service worker caches only the
  offline shell/static assets and **never** `/api/`.
- Registration is production-only.

---

## 4. Verification

- Frontend typecheck, 19 tests and production build: pass.
- Static manifest/service-worker tests: pass.
- No APK was produced; no emulator/device install was performed.
- `ANDROID_HOME` remains invalid; no SDK was downloaded (budget/owner action).

---

## 5. Limitations / blockers

1. **No APK or iOS project.** Android SDK is absent and `ANDROID_HOME` is stale;
   Xcode/iOS tooling is unavailable. `docs/ANDROID_BUILD.md` and `IOS_BUILD.md`
   remain accurate at the "not built" level.
2. **No Capacitor voice plugin.** Android WebView does not implement
   `SpeechRecognition`; the browser wake-word feature therefore does not work in the
   shell even with `RECORD_AUDIO`. A speech plugin or the server voice path is
   required.
3. **No push notifications** (FCM/APNs) and no web-push VAPID. In-app notifications
   are now reachable on mobile, but there is no background delivery.
4. The shell still loads the remote web app; offline writes and bundled assets are
   not provided.
5. PWA icons are SVG only; PNG 192/512 and `apple-touch-icon` are still missing.
6. Mobile layout for dense pages (memory, analytics) was not device-tested.

---

## 6. Owner actions

- Install Android SDK and set a valid `ANDROID_HOME`/`local.properties`, or keep the
  Java 17 pin and use a CI image with SDK 35. Then run
  `npx cap sync android` and `gradlew assembleDebug`.
- Decide on FCM/APNs or explicitly accept in-app-only notifications.
- Provide macOS/Xcode access if an iOS build is required.

---

## 7. Files

- `apps/web/components/app-shell.tsx`
- `apps/mobile-capacitor/android/app/build.gradle`
- `apps/mobile-capacitor/android/app/src/main/AndroidManifest.xml`
- `apps/web/app/manifest.ts`, `apps/web/public/sw.js` (verified, unchanged)
- `docs/ANDROID_BUILD.md`, `docs/IOS_BUILD.md`, `docs/PHASE6_MOBILE_APPLICATION.md`
