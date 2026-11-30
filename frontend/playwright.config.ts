import { defineConfig, devices } from '@playwright/test';

const baseURL = process.env.PLAYWRIGHT_BASE_URL ?? 'http://localhost:3000';
const isLocal = /^https?:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(baseURL);

// The helpers in e2e/helpers/api.ts create users through the API. Against a live frontend they
// must target the live API as well; a silent fall back to localhost would fail every test late.
if (!isLocal && !process.env.API_BASE_URL && !process.env.NEXT_PUBLIC_API_BASE_URL) {
  throw new Error(
    'Set API_BASE_URL to the live API URL when PLAYWRIGHT_BASE_URL is not localhost.',
  );
}

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  // A live deployment answers slower than localhost (login alone can take several seconds on a
  // cold or busy API), so the budgets are larger than Playwright's defaults. They bound web-first
  // assertions; no test waits for a fixed time.
  timeout: 60_000,
  expect: { timeout: 20_000 },
  reporter: [['list'], ['html', { outputFolder: 'playwright-report', open: 'never' }]],
  use: {
    baseURL,
    actionTimeout: 20_000,
    navigationTimeout: 30_000,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    // HTML5 drag-and-drop has no touch support, so mobile runs the layout spec only (TG-03).
    { name: 'mobile', use: { ...devices['Pixel 5'] }, testMatch: /pages\.spec\.ts/ },
  ],
});
