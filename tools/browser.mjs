import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
export function existingBrowser() {
  if (process.env.CONTRACTLAB_BROWSER) return process.env.CONTRACTLAB_BROWSER;
  const cache = path.join(os.homedir(), 'AppData/Local/ms-playwright');
  const shells = fs.existsSync(cache) ? fs.readdirSync(cache).filter(x => /^chromium_headless_shell-\d+$/.test(x)).sort().reverse() : [];
  if (shells[0]) return path.join(cache, shells[0], 'chrome-headless-shell-win64/chrome-headless-shell.exe');
  return undefined;
}
