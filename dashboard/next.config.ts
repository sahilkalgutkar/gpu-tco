import type { NextConfig } from "next";

// The dashboard is static: every number is computed at build time from data/release.json,
// or in the browser by lib/model.ts when someone moves a slider. No server needed.
// GitHub Pages serves the repo as a project page under /gpu-tco; the deploy workflow sets
// NEXT_PUBLIC_BASE_PATH, local builds leave it empty.
const basePath = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

const nextConfig: NextConfig = {
  output: "export",
  basePath,
  trailingSlash: true,
  images: { unoptimized: true },
};

export default nextConfig;
