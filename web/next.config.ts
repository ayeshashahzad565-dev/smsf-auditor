import type { NextConfig } from "next";

// FastAPI, as seen from the Next.js server. The browser only ever talks to Next.js.
const API_URL = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
  experimental: {
    // A full test run with local AI explanations can take minutes on a 16 GB M1.
    proxyTimeout: 10 * 60 * 1000,
  },
};

export default nextConfig;
