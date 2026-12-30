import type { NextConfig } from "next";

// A folder of static files: no server to run, and no data leaves the page.
const config: NextConfig = { output: "export", trailingSlash: true, reactStrictMode: true };
export default config;
