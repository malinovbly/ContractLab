import { defineConfig } from '@playwright/test';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
const cache = path.join(os.homedir(), 'AppData/Local/ms-playwright');
const shells = fs.existsSync(cache)
  ? fs
      .readdirSync(cache)
      .filter((x) => /^chromium_headless_shell-\d+$/.test(x))
      .sort()
      .reverse()
  : [];
const executablePath =
  process.env.CONTRACTLAB_BROWSER ||
  (shells[0]
    ? path.join(cache, shells[0], 'chrome-headless-shell-win64/chrome-headless-shell.exe')
    : undefined);
export default defineConfig({
  testDir: './e2e',
  workers: 1,
  timeout: 60000,
  retries: 0,
  reporter: [['list'], ['json', { outputFile: '../work/playwright-results.json' }]],
  use: {
    channel: executablePath ? undefined : 'msedge',
    launchOptions: { executablePath },
    headless: true,
    trace: 'off',
    video: 'off',
    screenshot: 'off',
    viewport: { width: 1440, height: 1000 },
  },
});
