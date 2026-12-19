import { randomUUID } from "node:crypto";
import { existsSync } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

const root = path.dirname(fileURLToPath(import.meta.url));
const python = path.resolve(root, "..", ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
process.env.PORTFOLIO_E2E_TOKEN ??= randomUUID();

// Windows sandboxed shells can redirect LOCALAPPDATA away from the installed
// Playwright browsers. Keep an explicit cache selection and the normal default
// when present, otherwise reuse the cache under the user's home directory.
if (process.platform === "win32" && process.env.PLAYWRIGHT_BROWSERS_PATH === undefined) {
  const userCache = path.join(homedir(), "AppData", "Local", "ms-playwright");
  const defaultCache = path.join(process.env.LOCALAPPDATA ?? path.dirname(userCache), "ms-playwright");
  if (!existsSync(defaultCache) && existsSync(userCache)) {
    process.env.PLAYWRIGHT_BROWSERS_PATH = userCache;
  }
}

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1, // The browser tests reset their shared, disposable database.
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 8_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:4174",
    extraHTTPHeaders: { "X-Portfolio-Request": "1" },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "api-client", testMatch: "**/unit/*.spec.ts" },
    { name: "chromium", testMatch: "**/e2e/*.spec.ts", use: { ...devices["Desktop Chrome"] } },
  ],
  webServer: [
    {
      command: `"${python}" tests/support/backend.py`,
      cwd: root,
      url: "http://127.0.0.1:5012/__e2e/health",
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        PORTFOLIO_E2E_TOKEN: process.env.PORTFOLIO_E2E_TOKEN,
        PORTFOLIO_DB_KEY: "",
        PORTFOLIO_ENCRYPTED_DB: "",
        DATABASE_URL: "",
        PYTHONUTF8: "1",
      },
    },
    {
      command: "node node_modules/vite/bin/vite.js preview --config tests/support/vite.config.ts",
      cwd: root,
      url: "http://127.0.0.1:4174",
      reuseExistingServer: false,
      timeout: 30_000,
    },
  ],
});
