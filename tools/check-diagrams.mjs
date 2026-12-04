import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { existingBrowser } from './browser.mjs';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(root, 'frontend/package.json'));
const { chromium } = require('@playwright/test');
const browser = await chromium.launch({ executablePath: existingBrowser(), channel: existingBrowser() ? undefined : 'msedge', headless: true });
const directory = path.join(root, '.local/docs-render'); fs.mkdirSync(directory, { recursive: true });
const results = [];
try {
  const page = await browser.newPage();
  await page.setContent('<!doctype html><html><body><main id="diagrams"></main></body></html>');
  await page.addScriptTag({ path: path.join(root, 'frontend/node_modules/mermaid/dist/mermaid.min.js') });
  await page.evaluate(() => globalThis.mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'neutral' }));
  for (const file of ['ARCHITECTURE.md', 'PLAN.md']) {
    const text = fs.readFileSync(path.join(root, file), 'utf-8');
    for (const match of text.matchAll(/```mermaid\r?\n([\s\S]*?)```/g)) {
      const id = 'diagram' + results.length;
      const svg = await page.evaluate(async ({ id, definition }) => (await globalThis.mermaid.render(id, definition)).svg, { id, definition: match[1] });
      if (!svg.includes('<svg')) throw new Error('Missing rendered SVG');
      fs.writeFileSync(path.join(directory, id + '.svg'), svg);
      results.push({ file, id, rendered: true });
    }
  }
  fs.writeFileSync(path.join(root, 'docs/evidence/diagrams.json'), JSON.stringify({ browser: browser.version(), results }, null, 2));
  console.log(JSON.stringify({ rendered: results.length, browser: browser.version() }));
} finally { await browser.close(); }
