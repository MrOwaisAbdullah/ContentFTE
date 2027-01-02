import { existsSync } from "node:fs";
import path from "node:path";
import type { NextConfig } from "next";

// The repo keeps one .env at its root for the engine and the console. A variable that is already set (the host's
// environment, or console/.env.local) is left as it is. In the Docker image there is no such file.
const rootEnv = path.join(__dirname, "..", ".env");
if (existsSync(rootEnv)) process.loadEnvFile(rootEnv);

// Response headers for every route (plan SEC-15). These are the ones that can't
// break the app. A full script-src CSP needs per-request nonces to coexist with
// Next's inline bootstrap scripts — add that separately and test it in a browser.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  // Modern equivalent of X-Frame-Options; blocks clickjacking of the operator console.
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; form-action 'self'" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  ...(process.env.NODE_ENV === "production"
    ? [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }]
    : []),
];

const nextConfig: NextConfig = {
  // A second build can run beside a live `next dev` (which owns .next) by setting NEXT_DIST_DIR.
  distDir: process.env.NEXT_DIST_DIR || ".next",
  // Avoid Next.js inferring the wrong workspace root from the parent lockfile.
  outputFileTracingRoot: __dirname,
  poweredByHeader: false,
  // A page seen in the last 30 seconds opens at once when you go back to it. Saving anything clears this.
  experimental: { staleTimes: { dynamic: 30 } },
  // The dev-only floating badge sits over the bottom of the sidebar on small screens.
  devIndicators: false,
  // Pages that were merged into others; old links and bookmarks keep working.
  async redirects() {
    return [
      { source: "/stages", destination: "/logs?kind=stage", permanent: false },
      { source: "/media", destination: "/articles", permanent: false },
      { source: "/instances", destination: "/engine", permanent: false },
    ];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
  // Behind a reverse proxy (Dokploy/nginx) that rewrites Host, Server Actions
  // reject requests whose Origin doesn't match x-forwarded-host. If actions
  // start failing with "Invalid Server Actions request" after deploy, list the
  // public hostname here:
  // experimental: { serverActions: { allowedOrigins: ["console.example.com"] } },
};

export default nextConfig;
