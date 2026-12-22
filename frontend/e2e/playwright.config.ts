import { defineConfig } from "@playwright/test";

// Uses Playwright's own Chromium unless E2E_CHANNEL names an installed browser (e.g. "msedge").
export default defineConfig({
  testDir: ".",
  timeout: 120_000,
  forbidOnly: Boolean(process.env.CI),
  fullyParallel: true,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    channel: process.env.E2E_CHANNEL || undefined,
    actionTimeout: 8_000,
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
});
