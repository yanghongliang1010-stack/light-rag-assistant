import { defineConfig } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";

const browserTestPort = Number.parseInt(process.env.QA_CORE_BROWSER_TEST_PORT || "8874", 10);
if (!Number.isInteger(browserTestPort) || browserTestPort < 1024 || browserTestPort > 65534) {
  throw new Error("QA_CORE_BROWSER_TEST_PORT must be between 1024 and 65534.");
}

export default defineConfig({
  testDir: "./e2e", testMatch: "*.spec.mjs", fullyParallel: false, workers: 2, // 两个独立库并行，每个项目仍串行。
  retries: 0, timeout: 45000, expect: { timeout: 10000 }, reporter: "list",
  outputDir: process.env.QA_CORE_E2E_OUTPUT || join(tmpdir(), "qa-core-browser-results"),
  use: {
    baseURL: `http://127.0.0.1:${browserTestPort}`, reducedMotion: "reduce",
    screenshot: "only-on-failure", trace: "retain-on-failure",
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } : {},
  },
  projects: [
    { name: "desktop-1440", workers:1, use: { baseURL: `http://127.0.0.1:${browserTestPort}`, browserName: "chromium", viewport: { width: 1440, height: 900 } } },
    { name: "desktop-1024", workers:1, use: { baseURL: `http://127.0.0.1:${browserTestPort+1}`, browserName: "chromium", viewport: { width: 1024, height: 768 } } },
  ],
  // 原两个视口共用单个数据库，前一组新增商品会污染后一组的基线。
  webServer: [browserTestPort,browserTestPort+1].map(port=>({
    command: `QA_CORE_BROWSER_TEST_PORT=${port} node e2e/start-backend.mjs`,
    url: `http://127.0.0.1:${port}/api/v1/health/live`,
    reuseExistingServer:false,timeout:60000,
    gracefulShutdown:{signal:"SIGTERM",timeout:10000},
  })),
  /* 原单服务配置保留：
  webServer: {
    command: "node e2e/start-backend.mjs", url: `http://127.0.0.1:${browserTestPort}/api/v1/health/live`,
    reuseExistingServer: false, timeout: 60000,
    gracefulShutdown: { signal: "SIGTERM", timeout: 10000 },
  },
  */
});
