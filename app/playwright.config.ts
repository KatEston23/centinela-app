import { existsSync } from "node:fs";
import { defineConfig } from "@playwright/test";

const preinstalled = "/opt/pw-browsers/chromium";

export default defineConfig({
  testDir: "tests/e2e",
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: {
    baseURL: "http://localhost:4173/centinela-app/",
    locale: "es-ES",
    timezoneId: "Europe/Dublin",
    serviceWorkers: "block",
    launchOptions: existsSync(preinstalled) ? { executablePath: preinstalled } : {},
  },
  projects: [
    { name: "movil", use: { viewport: { width: 390, height: 844 }, hasTouch: true } },
    { name: "escritorio", use: { viewport: { width: 1280, height: 800 } } },
  ],
  webServer: { command: "npm run preview", url: "http://localhost:4173/centinela-app/", reuseExistingServer: !process.env.CI },
});
