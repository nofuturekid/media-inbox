import { defineConfig, devices } from '@playwright/test';

// A browser that is already installed can be used instead of the one Playwright downloads.
const executablePath = process.env.CHROMIUM_PATH;

export default defineConfig({
  testDir: 'tests',
  outputDir: 'test-results',
  // All tests share one server and one queue.
  workers: 1,
  timeout: 40_000,
  use: {
    baseURL: 'http://127.0.0.1:8797',
    locale: 'en-US',
    screenshot: 'only-on-failure',
    launchOptions: { executablePath },
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    {
      name: 'phone',
      testIgnore: 'extension.spec.ts',
      use: { ...devices['Pixel 7'], locale: 'de-DE' },
    },
  ],
  webServer: {
    command: 'uv run python web/tests/server.py',
    cwd: '..',
    url: 'http://127.0.0.1:8797/health',
    timeout: 60_000,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5000 },
  },
});
