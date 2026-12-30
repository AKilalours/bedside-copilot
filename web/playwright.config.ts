import { defineConfig } from "@playwright/test";

// Uses the Chrome already installed, on this computer and on the CI machine.
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  workers: 4,
  forbidOnly: !!process.env.CI,
  timeout: 20_000,
  use: { baseURL: "http://127.0.0.1:4173", channel: "chrome", viewport: { width: 1440, height: 900 } },
  webServer: { command: "node serve.mjs", url: "http://127.0.0.1:4173", reuseExistingServer: !process.env.CI },
});
