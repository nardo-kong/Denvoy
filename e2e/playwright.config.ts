// Single-workspace is the product default; set E2E_SINGLE_TENANT=false to run
// the legacy multi-tenant specs against a multi-tenant deployment.
process.env.E2E_SINGLE_TENANT ??= "true";

import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  timeout: 180_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["junit", { outputFile: "results/junit.xml" }], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "https://wmhotel.tail05ae80.ts.net",
    ignoreHTTPSErrors: false,
    trace: "retain-on-failure",
    video: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  outputDir: "results/artifacts",
});
