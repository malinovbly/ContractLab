import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';

const configFile = process.env.CONTRACTLAB_CONFIG;
if (!configFile) throw new Error('Isolated test installation is required');
const config = JSON.parse(fs.readFileSync(configFile, 'utf-8')) as {
  mode: string;
  origin: string;
  directory: string;
  ports: { baseline: number };
};
if (config.mode !== 'test')
  throw new Error('E2E cannot use a developer or production installation');

test('real browser: login, contracts, broken run, fixed replay, exports and responsive UI', async ({
  page,
}) => {
  fs.writeFileSync(path.join(config.directory, 'candidate-mode'), 'broken');
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.name));
  await page.goto(config.origin);
  await expect(page.getByRole('heading', { name: 'Войти в ContractLab' })).toBeVisible();
  await page.getByLabel('Логин', { exact: true }).fill('operator');
  await page
    .getByLabel('Пароль', { exact: true })
    .fill(fs.readFileSync(path.join(config.directory, 'operator-password'), 'utf-8'));
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Ваши проекты' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Создать демо-проект' })).toHaveCount(0); // test mode has no demo onboarding button
  // Synthetic fixture setup is a real authenticated API action, not a mocked product response.
  const me = await (await page.request.get(config.origin + '/api/v1/auth/me')).json();
  const demoResponse = await page.request.post(config.origin + '/api/v1/demo-project', {
    headers: { Origin: config.origin, 'X-CSRF-Token': me.csrf },
    data: {},
  });
  expect(demoResponse.status()).toBe(201);
  const demo = await demoResponse.json();
  await page.goto(`${config.origin}/p/${demo.id}/overview`);
  await expect(page.getByRole('heading', { name: demo.name, exact: true })).toBeVisible();
  const overviewAccessibility = await new AxeBuilder({ page }).analyze();
  expect(
    overviewAccessibility.violations.filter((v) =>
      ['serious', 'critical'].includes(v.impact || ''),
    ),
  ).toEqual([]);
  await page.screenshot({ path: path.join(config.directory, 'overview-1440.png'), fullPage: true });
  await page
    .getByRole('link', { name: /Контракты$/, exact: false })
    .first()
    .click();
  await page.getByLabel('Ревизия Baseline').selectOption(demo.specs.baseline);
  await page.getByLabel('Ревизия Candidate').selectOption(demo.specs['candidate-broken']);
  await page.getByRole('button', { name: 'Сравнить контракты' }).click();
  await expect(
    page.getByText('Только статический анализ · поведение и доступ не проверялись'),
  ).toBeVisible();
  await expect(page.getByText('! Найдены изменения')).toBeVisible();
  await page.getByRole('link', { name: /Прогоны$/ }).click();
  await page.getByLabel('Ревизия конфигурации').selectOption(demo.configurations.broken);
  await page.getByRole('button', { name: 'Проверить preflight' }).click();
  await expect(page.getByText(/Preflight пройден/)).toBeVisible();
  await page.getByRole('button', { name: 'Запустить проверку' }).click();
  await expect(page.getByText('! Найдены изменения', { exact: true })).toBeVisible({
    timeout: 45000,
  });
  const brokenId = page.url().split('/').at(-1)!;
  await page.reload();
  await expect(page.getByText('! Найдены изменения', { exact: true })).toBeVisible();
  await page.getByLabel('Категория находок').selectOption('access');
  await expect(page.getByRole('cell', { name: /Ожидался статус 403; получен 200/ })).toBeVisible();
  await page.screenshot({ path: path.join(config.directory, 'broken-1440.png'), fullPage: true });
  const resultAccessibility = await new AxeBuilder({ page }).analyze();
  expect(
    resultAccessibility.violations.filter((v) => ['serious', 'critical'].includes(v.impact || '')),
  ).toEqual([]);
  fs.writeFileSync(path.join(config.directory, 'candidate-mode'), 'fixed');
  await page
    .getByLabel('Новая candidate spec (необязательно)')
    .selectOption(demo.specs['candidate-fixed']);
  await page.getByRole('button', { name: 'Выполнить replay' }).click();
  await expect(page.getByText('✓ Проверка пройдена', { exact: true })).toBeVisible({
    timeout: 45000,
  });
  const fixedId = page.url().split('/').at(-1)!;
  const fixed = await (await page.request.get(config.origin + '/api/v1/runs/' + fixedId)).json();
  expect(fixed.parent_run_id).toBe(brokenId);
  expect(fixed.coverage.executed).toBe(8);
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Скачать HTML' }).click();
  const download = await downloadPromise;
  await download.saveAs(path.join(config.directory, 'fixed-report.html'));
  for (const width of [768, 360]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    ).toBe(true);
    const accessibility = await new AxeBuilder({ page }).analyze();
    expect(
      accessibility.violations.filter((v) => ['serious', 'critical'].includes(v.impact || '')),
    ).toEqual([]);
    await page.screenshot({
      path: path.join(config.directory, `fixed-${width}.png`),
      fullPage: true,
    });
  }
  await page.getByRole('button', { name: 'Выполнить replay' }).click();
  await page.getByRole('button', { name: 'Отменить прогон' }).click();
  await expect(page.getByText('× Отменено', { exact: true })).toBeVisible({ timeout: 15000 });
  const cancelledId = page.url().split('/').at(-1)!;
  // A further replay on the child must have a new idempotency key. Its network
  // failure must remain incomplete, even though the preceding report passed.
  const root = path.resolve(import.meta.dirname, '../..');
  execFileSync(
    path.join(root, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'),
    [path.join(root, 'tools/test_fault.py'), configFile],
    { windowsHide: true },
  );
  await page.getByRole('button', { name: 'Выполнить replay' }).click();
  await expect(page.getByText('! Проверка неполная', { exact: true })).toBeVisible({
    timeout: 45000,
  });
  const unavailableId = page.url().split('/').at(-1)!;
  const unavailable = await (
    await page.request.get(config.origin + '/api/v1/runs/' + unavailableId)
  ).json();
  expect(unavailable.parent_run_id).toBe(cancelledId);
  expect(unavailable.gate).toBe('incomplete');
  await page.getByRole('button', { name: 'Меню навигации' }).click();
  await page.getByRole('link', { name: /Среды и actors$/ }).click();
  await expect(page.getByRole('heading', { name: 'Среды и actors' })).toBeVisible();
  expect(errors).toEqual([]);
  fs.writeFileSync(
    path.join(config.directory, 'e2e-summary.json'),
    JSON.stringify({
      brokenId,
      fixedId,
      cancelledId,
      unavailableId,
      viewports: [1440, 768, 360],
      pageErrors: errors.length,
      axeSeriousCritical: 0,
    }),
  );
});

test('real browser: invalid import and target, write-only secret, revoke and invalid draft', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.name));
  await page.goto(config.origin);
  await page
    .getByLabel('Пароль', { exact: true })
    .fill(fs.readFileSync(path.join(config.directory, 'operator-password'), 'utf-8'));
  await page.getByRole('button', { name: 'Войти', exact: true }).click();
  await page.getByLabel('Название проекта', { exact: true }).fill('UI negative scenarios');
  await page.getByRole('button', { name: 'Создать проект', exact: true }).click();
  await page
    .getByRole('link', { name: /Контракты$/ })
    .first()
    .click();
  await page.getByLabel('Загрузить Baseline').setInputFiles({
    name: 'unsupported.json',
    mimeType: 'application/json',
    buffer: Buffer.from('{"openapi":"3.1.0"}'),
  });
  await expect(page.getByText('Поддерживается OpenAPI 3.0.x', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: /Среды и actors$/ }).click();
  await page.getByLabel('Название', { exact: true }).fill('Synthetic target');
  await page.getByLabel('Разрешённый base URL').fill('http://169.254.169.254/latest');
  const denied = page.waitForResponse(
    (r) => r.url().endsWith('/environments') && r.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Сохранить среду' }).click();
  expect((await denied).status()).toBe(422);
  await expect(page.getByRole('alert')).toBeVisible();
  await expect(page.getByLabel('Название', { exact: true })).toHaveValue('Synthetic target');
  await page.getByLabel('Разрешённый base URL').fill(`http://127.0.0.1:${config.ports.baseline}`);
  const saved = page.waitForResponse(
    (r) => r.url().endsWith('/environments') && r.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Сохранить среду' }).click();
  const environment = await (await saved).json();
  await page.getByRole('combobox', { name: 'Среда', exact: true }).selectOption(environment.id);
  await page.getByLabel('Токен / API key').fill('synthetic-ui-credential-value');
  await page.getByRole('button', { name: 'Записать credential' }).click();
  await expect(
    page.getByText('Credential зашифрован и сохранён. Значение очищено из формы.'),
  ).toBeVisible();
  await expect(page.getByLabel('Токен / API key')).toHaveValue('');
  expect(await page.locator('body').innerText()).not.toContain('synthetic-ui-credential-value');
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Отозвать', exact: true }).click();
  await expect(page.getByRole('cell', { name: 'Отозван', exact: true })).toBeVisible();
  await page.getByRole('link', { name: /Сценарии$/ }).click();
  await page.getByRole('button', { name: 'Новая конфигурация / черновик' }).click();
  await page.getByLabel('JSON конфигурации').fill('null');
  await page.getByRole('button', { name: 'Применить JSON' }).click();
  await expect(
    page.getByText('Конфигурация должна быть JSON-объектом', { exact: true }),
  ).toBeVisible();
  await page.getByRole('link', { name: /Настройки$/ }).click();
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Архивировать', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Вернуть из архива' })).toBeVisible();
  expect(errors).toEqual([]);
});
