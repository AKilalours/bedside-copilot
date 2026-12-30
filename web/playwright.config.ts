import { defineConfig } from "@playwright/test";

// Uses the Chrome already installed, on this computer and on the CI machine.
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  workers: 4,
  forbidOnly: !!process.env.CI,
  timeout: 20_000,
  use: { channel: "chrome", viewport: { width: 1440, height: 900 } },
  projects: [
    { name: "demo", testMatch: "review.spec.ts", use: { baseURL: "http://127.0.0.1:4173" } },
    { name: "server", testMatch: "saved.spec.ts", use: { baseURL: "http://127.0.0.1:4174" } },
  ],
  webServer: [
    { command: "node serve.mjs", url: "http://127.0.0.1:4173", reuseExistingServer: !process.env.CI },
    // always a new, empty database in a temporary folder
    { command: "bash e2e/server.sh", url: "http://127.0.0.1:4174/sign-in", reuseExistingServer: false },
  ],
});
