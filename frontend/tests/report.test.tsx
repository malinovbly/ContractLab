import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { Gate, ReportSummary } from '../src/main';
import { api, ApiError, configureAuth } from '../src/api';

describe('Release result presentation', () => {
  it('shows incomplete coverage without a success label', () => {
    render(
      <ReportSummary
        report={{
          mode: 'release-check',
          gate: 'incomplete',
          status: 'failed',
          coverage: { selected: 8, executed: 2, skipped: 0, errors: 1 },
          findings: [],
          stop_reason: 'request_deadline',
        }}
      />,
    );
    expect(screen.getByText('! Проверка неполная')).toBeVisible();
    expect(screen.queryByText('✓ Проверка пройдена')).toBeNull();
    expect(screen.getByText('request_deadline')).toBeVisible();
    expect(screen.getByText('2')).toBeVisible();
  });
  it('labels queued work before there is a terminal result', () => {
    render(<Gate gate="incomplete" status="queued" />);
    expect(screen.getByText('◷ В очереди')).toBeVisible();
    expect(screen.queryByText('✓ Проверка пройдена')).toBeNull();
  });
  it('distinguishes static analysis from behavior/access validation', () => {
    render(
      <ReportSummary
        report={{
          mode: 'contract-only',
          gate: 'pass',
          status: 'completed',
          coverage: { selected: 3, executed: 3, skipped: 0, errors: 0 },
          findings: [],
        }}
      />,
    );
    expect(screen.getByText(/поведение и доступ не проверялись/)).toBeVisible();
  });
});
describe('API session boundary', () => {
  it('forwards field errors without retrying a mutation', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          detail: 'Ошибка поля',
          field_errors: [{ pointer: '/body/name', code: 'required' }],
        }),
        { status: 422 },
      ),
    );
    configureAuth('csrf', () => {});
    await expect(api('/projects', 'POST', { name: '' }, 'stable-key')).rejects.toBeInstanceOf(
      ApiError,
    );
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][1]?.headers).toMatchObject({
      'X-CSRF-Token': 'csrf',
      'Idempotency-Key': 'stable-key',
    });
    fetch.mockRestore();
  });
  it('signals expired sessions and never returns unauthorized data', async () => {
    const expired = vi.fn();
    configureAuth('csrf', expired);
    const fetch = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response('{}', { status: 401 }));
    await expect(api('/projects')).rejects.toBeInstanceOf(ApiError);
    expect(expired).toHaveBeenCalledOnce();
    fetch.mockRestore();
  });
});
