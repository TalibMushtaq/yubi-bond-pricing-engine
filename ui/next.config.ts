import type { NextConfig } from "next";

// The browser only ever talks to this app; the route handler proxies /api/engine/*.
const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
};

export default nextConfig;
