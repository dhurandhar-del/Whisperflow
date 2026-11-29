import type { NextConfig } from "next";

/**
 * The browser only ever talks to this origin. /v2/* (the API) and
 * /dev-idp/* (the local identity emulator) are proxied to the Python API,
 * so its HTTP-only session cookie is first-party and its Origin check sees
 * this site. Rewrites are resolved at build time: set API_ORIGIN before
 * `next build`.
 */
const API_ORIGIN = (process.env.API_ORIGIN ?? "http://localhost:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // The floating dev badge overlaps the bottom navigation on phones.
  devIndicators: false,
  async rewrites() {
    return [
      { source: "/v2/:path*", destination: `${API_ORIGIN}/v2/:path*` },
      { source: "/dev-idp/:path*", destination: `${API_ORIGIN}/dev-idp/:path*` },
    ];
  },
};

export default nextConfig;
