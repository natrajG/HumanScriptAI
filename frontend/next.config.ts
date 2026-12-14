import type { NextConfig } from "next";

const proxyTarget = (process.env.API_PROXY_TARGET || "http://localhost:8010").replace(/\/$/, "");

const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  async rewrites() {
    // Same-origin API in development (and in `next start` without nginx). In production behind nginx,
    // /api/ is routed to the API before reaching Next, so this rewrite is never hit.
    if (process.env.NODE_ENV === "production" && !process.env.API_PROXY_TARGET) return [];
    return [{ source: "/api/v1/:path*", destination: `${proxyTarget}/api/v1/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        ],
      },
    ];
  },
};

export default nextConfig;
