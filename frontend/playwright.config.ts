import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests/browser",
  testMatch: "**/*.e2e.ts",
  use: {
    baseURL: "http://workspace.invalid",
    viewport: { width: 1440, height: 900 },
    serviceWorkers: "block",
  },
  reporter: "list",
  outputDir: "node_modules/.cache/browser-results",
});
