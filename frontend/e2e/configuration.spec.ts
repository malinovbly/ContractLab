import { expect, test } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const configFile = process.env.CONTRACTLAB_CONFIG;
if (!configFile) throw new Error('Isolated test installation required');
const config = JSON.parse(fs.readFileSync(configFile, 'utf-8')) as {
  mode: string;
  origin: string;
  directory: string;
  ports: { baseline: number; candidate: number };
};
if (config.mode !== 'test') throw new Error('Only synthetic test installations');

test('configure through UI: project, valid imports, environments, preflight, run and export', async ({
  page,
}) => {
  await page.goto(config.origin);
  await page
    .getByLabel('Пароль', { exact: true })
    .fill(fs.readFileSync(path.join(config.directory, 'operator-password'), 'utf-8'));
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await page.getByLabel('Название проекта').fill('UI configuration acceptance');
  await page.getByRole('button', { name: 'Создать проект', exact: true }).click();
  await page
    .getByRole('link', { name: /Контракты$/ })
    .first()
    .click();
  const specIds: Record<string, string> = {};
  for (const [side, label, expected] of [
    ['baseline', 'Baseline', 'ok'],
    ['candidate', 'Candidate', 'healthy'],
  ]) {
    const spec = {
      openapi: '3.0.3',
      info: { title: `Synthetic ${side} health`, version: '1.0' },
      paths: {
        '/health': {
          get: {
            responses: {
              '200': {
                description: 'Health',
                content: {
                  'application/json': {
                    schema: {
                      type: 'object',
                      required: ['status'],
                      additionalProperties: false,
                      properties: { status: { type: 'string', enum: [expected] } },
                    },
                  },
                },
              },
            },
          },
        },
      },
    };
    const saved = page.waitForResponse(
      (r) => r.url().endsWith('/specs') && r.request().method() === 'POST',
    );
    await page.getByLabel(`Загрузить ${label}`).setInputFiles({
      name: `${side}.json`,
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify(spec)),
    });
    const response = await saved;
    expect(response.status()).toBe(201);
    specIds[side] = (await response.json()).id;
  }
  await page.getByRole('button', { name: 'Сравнить контракты' }).click();
  await expect(page.getByText('! Найдены изменения', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: /Среды и actors$/ }).click();
  const environmentIds: Record<string, string> = {};
  for (const side of ['baseline', 'candidate'] as const) {
    await page.getByLabel('Название', { exact: true }).fill(`UI ${side}`);
    await page.getByLabel('Разрешённый base URL').fill(`http://127.0.0.1:${config.ports[side]}`);
    await page.getByRole('combobox', { name: 'Аутентификация цели' }).selectOption('none');
    const saved = page.waitForResponse(
      (r) => r.url().endsWith('/environments') && r.request().method() === 'POST',
    );
    await page.getByRole('button', { name: 'Сохранить среду' }).click();
    const response = await saved;
    expect(response.status()).toBe(201);
    environmentIds[side] = (await response.json()).id;
  }
  await page.getByRole('link', { name: /Сценарии$/ }).click();
  await page.getByRole('button', { name: 'Новая конфигурация / черновик' }).click();
  await page.getByLabel('JSON конфигурации').fill(
    JSON.stringify({
      schema_version: 1,
      label: 'Health release acceptance',
      baseline_spec: specIds.baseline,
      candidate_spec: specIds.candidate,
      baseline_environment: environmentIds.baseline,
      candidate_environment: environmentIds.candidate,
      credentials: { baseline: {}, candidate: {} },
      operations: [{ method: 'GET', path: '/health', actor: 'alice', positive: 1, negative: 0 }],
      manual_cases: [],
      fixtures: {},
      ignore: [],
      sort: [],
      exceptions: [],
      seed: 42,
      max_cases: 320,
    }),
  );
  await page.getByRole('button', { name: 'Применить JSON' }).click();
  await page.getByRole('button', { name: 'Проверить preflight' }).click();
  await expect(
    page.getByText('До 1 случаев / 2 запросов. Связь ещё не проверялась.'),
  ).toBeVisible();
  const saved = page.waitForResponse(
    (r) => r.url().endsWith('/configurations') && r.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Сохранить новую ревизию' }).click();
  const revision = await (await saved).json();
  await page.getByLabel('Ревизия конфигурации').selectOption(revision.id);
  await page.getByRole('button', { name: 'Проверить preflight' }).click();
  await page.getByRole('button', { name: 'Запустить проверку' }).click();
  await expect(page.getByText('! Найдены изменения', { exact: true })).toBeVisible({
    timeout: 45000,
  });
  await page.getByRole('button', { name: 'Детали', exact: true }).first().click();
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Скачать JSON' }).click();
  const download = await downloadPromise;
  await download.saveAs(path.join(config.directory, 'ui-configured-report.json'));
  const report = JSON.parse(
    fs.readFileSync(path.join(config.directory, 'ui-configured-report.json'), 'utf-8'),
  );
  expect(report.gate).toBe('regression');
  expect(report.coverage).toEqual({ selected: 1, executed: 1, skipped: 0, errors: 0 });
  expect(
    report.findings.some((finding: { category: string }) => finding.category === 'schema'),
  ).toBe(true);
});
