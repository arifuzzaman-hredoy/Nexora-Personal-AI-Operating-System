import type { NextConfig } from "next";

// The browser talks to the Next.js origin only; requests under /api/* are
// proxied to the FastAPI service. This keeps the session cookie same-origin
// (so server components can read it) and removes the need for CORS in the
// browser.
const API_INTERNAL_URL = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${API_INTERNAL_URL}/api/:path*`,
      },
    ];
  },
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
          {
            // Camera + microphone are same-origin only for the explicit,
            // consent-gated Jarvis LIVE CAMERA / SHARE SCREEN and voice
            // controls (never continuous/background capture).
            key: "Permissions-Policy",
            value: "camera=(self), microphone=(self), geolocation=()",
          },
        ],
      },
    ];
  },
};

export default nextConfig;
