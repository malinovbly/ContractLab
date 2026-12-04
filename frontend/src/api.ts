export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public fields: { pointer: string; code: string }[] = [],
  ) {
    super(message);
  }
}
let csrf = '';
let expire: (() => void) | undefined;
export function configureAuth(value: string, onExpire: () => void) {
  csrf = value;
  expire = onExpire;
}
export async function api<T>(
  path: string,
  method = 'GET',
  body?: unknown,
  key?: string,
): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== 'GET') headers['X-CSRF-Token'] = csrf;
  if (key) headers['Idempotency-Key'] = key;
  if (body && !(body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await fetch('/api/v1' + path, {
    method,
    credentials: 'same-origin',
    headers,
    body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    if (response.status === 401 && path !== '/auth/login') expire?.();
    throw new ApiError(
      response.status,
      problem.detail || 'Не удалось выполнить запрос',
      problem.field_errors || [],
    );
  }
  return response.json() as Promise<T>;
}
export type Project = {
  id: string;
  name: string;
  archived_at: string | null;
  created_at: string;
  latest_run?: Run | null;
};
export type Finding = {
  category: string;
  rule_id: string;
  operation: string;
  pointer: string;
  severity: string;
  message: string;
  side: string;
  case_id?: string;
  accepted_reason?: string;
};
export type Coverage = { selected: number; executed: number; skipped: number; errors: number };
export type Report = {
  mode: string;
  gate: string;
  status: string;
  coverage: Coverage;
  findings: Finding[];
  stop_reason?: string;
  baseline_defect?: boolean;
  generation_notes?: unknown[];
};
export type Run = {
  id: string;
  project_id: string;
  config_id: string;
  status: string;
  gate: string;
  coverage: Coverage;
  created_at: string;
  finished_at?: string;
  parent_run_id?: string;
  manifest_digest?: string;
  report?: Report;
  snapshot: { configuration: Config; replay_changes: unknown };
};
export type Spec = { id: string; label: string; hash: string; support: Record<string, string[]> };
export type Environment = {
  id: string;
  label: string;
  base_url: string;
  auth_mode: string;
  auth_header: string;
};
export type Credential = {
  id: string;
  actor: string;
  environment_id: string;
  present: boolean;
  revoked_at: string | null;
  created_at: string;
};
export type Operation = {
  path: string;
  method: 'GET';
  actor: string;
  path_parameters: Record<string, string | number>;
  positive: number;
  negative: number;
};
export type Manual = {
  path: string;
  method: 'GET';
  actor: string;
  path_parameters: Record<string, string | number>;
  query: Record<string, string | number | boolean>;
  expected_status: number;
  owner_pointer?: string;
  owner_value?: string;
  access: boolean;
};
export type Ignore = { operation: string; pointer: string; reason: string };
export type Config = {
  schema_version: number;
  label: string;
  baseline_spec: string;
  candidate_spec: string;
  baseline_environment: string;
  candidate_environment: string;
  credentials: Record<string, Record<string, string>>;
  operations: Operation[];
  manual_cases: Manual[];
  fixtures: Record<string, Record<string, string | number>>;
  ignore: Ignore[];
  sort: { operation: string; pointer: string; key: string; reason: string }[];
  exceptions: {
    operation: string;
    pointer: string;
    rule_id: string;
    reason: string;
    author: string;
    expires_at: string;
  }[];
  seed: number;
  max_cases: number;
};
export type Revision = { id: string; payload: Config; hash: string; created_at: string };
export type Case = {
  id: string;
  stable_id: string;
  operation: string;
  mode: string;
  actor: string;
  observations: {
    side: string;
    status?: number;
    error?: string;
    sample?: unknown;
    elapsed_ms?: number;
  }[];
};
export type Installation = {
  mode: string;
  version: string;
  allowed_targets: string[];
  retention_days: number;
  retention_runs: number;
};
