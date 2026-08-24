import type { NextConfig } from "next";
import { loadEnvConfig } from "@next/env";
import path from "path";

// Dùng chung .env.local ở repo root với backend (Titan SMTP, DEMO_CONTACT_EMAIL, …)
loadEnvConfig(path.join(__dirname, ".."));

const apiProxy = process.env.API_PROXY_TARGET ?? "http://127.0.0.1:8001";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Dev / Docker không qua nginx: proxy /api/v1 + SSE về backend (relative URL trên FE)
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: `${apiProxy}/api/v1/:path*` },
      { source: "/events/stream", destination: `${apiProxy}/events/stream` },
      { source: "/health", destination: `${apiProxy}/health` },
      { source: "/ready", destination: `${apiProxy}/ready` },
      // Trang 配信停止 (unsubscribe) public — link footer email có thể trỏ về frontend origin
      { source: "/compliance/:path*", destination: `${apiProxy}/compliance/:path*` },
    ];
  },
};

export default nextConfig;
