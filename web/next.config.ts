import type { NextConfig } from "next";

// Two builds of the same screen, both static files. out/ is the demo: no server, and nothing is saved.
// out-server/ is served by the local server (python -m server), which saves decisions.
const config: NextConfig = {
  output: "export", trailingSlash: true, reactStrictMode: true,
  basePath: process.env.BASE_PATH ?? "", // set when the demo is served from a subfolder, as on GitHub Pages
  ...(process.env.NEXT_PUBLIC_SAVING === "on" && { distDir: "out-server" }),
};
export default config;
