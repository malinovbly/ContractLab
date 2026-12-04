import {
  StrictMode,
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from 'react';
import { createRoot } from 'react-dom/client';
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  useNavigate,
  useParams,
} from 'react-router-dom';
import {
  api,
  ApiError,
  configureAuth,
  type Case,
  type Config,
  type Credential,
  type Environment,
  type Finding,
  type Installation,
  type Project,
  type Report,
  type Revision,
  type Run,
  type Spec,
} from './api';
import styles from './styles.module.css';

type User = { role: string; login: string; csrf: string };
const Context = createContext({
  tick: 0,
  refresh: () => {},
  logout: () => {},
  installation: null as Installation | null,
});
const date = (value: string) =>
  new Date(value).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
const active = (run: Run) => ['queued', 'preparing', 'running'].includes(run.status);
const titles: Record<string, string> = {
  contract: 'Контракт',
  behavior: 'Поведение',
  access: 'Доступ',
  assertion: 'Утверждения',
  schema: 'Схема ответа',
  execution: 'Ошибки исполнения',
};

function useLoad<T>(path: string | null) {
  const { tick } = useContext(Context);
  const [result, setResult] = useState<{ path: string; value: T }>();
  const [error, setError] = useState<Error>();
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let current = true;
    if (!path) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(undefined);
    api<T>(path)
      .then((value) => {
        if (current) setResult({ path, value });
      })
      .catch((error) => {
        if (current) setError(error);
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [path, tick]);
  return { data: result?.path === path ? result.value : undefined, error, loading };
}
function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error>();
  const [notice, setNotice] = useState('');
  async function act(action: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    setNotice('');
    try {
      await action();
    } catch (error) {
      setError(error instanceof Error ? error : new Error('Ошибка запроса'));
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, notice, setNotice, act };
}
function ErrorPanel({ error }: { error?: Error }) {
  const { refresh } = useContext(Context);
  return error ? (
    <div className={styles.error} role="alert">
      <strong>{error.message}</strong>
      {error instanceof ApiError &&
        error.fields.map((f, i) => (
          <p key={i}>
            <code>{f.pointer}</code> · {f.code}
          </p>
        ))}
      <button onClick={refresh}>Обновить данные</button>
    </div>
  ) : null;
}
function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className={styles.empty}>
      <div className={styles.emptyIcon} aria-hidden="true">
        ◇
      </div>
      <h2>{title}</h2>
      {children}
    </div>
  );
}
export function Gate({ gate, status }: { gate: string; status?: string }) {
  const pending = status && ['queued', 'preparing', 'running'].includes(status);
  const labels: Record<string, string> = {
    pass: '✓ Проверка пройдена',
    regression: '! Найдены изменения',
    incomplete: '! Проверка неполная',
    cancelled: '× Отменено',
  };
  return (
    <span className={`${styles.badge} ${styles[pending ? 'pending' : gate] || ''}`}>
      {pending ? (status === 'queued' ? '◷ В очереди' : '◷ Выполняется') : labels[gate] || gate}
    </span>
  );
}
function Loading() {
  return (
    <p role="status" className={styles.muted}>
      Загружаем данные…
    </p>
  );
}
function PageTitle({
  eyebrow,
  title,
  text,
  children,
}: {
  eyebrow?: string;
  title: string;
  text?: string;
  children?: ReactNode;
}) {
  return (
    <header className={styles.pageTitle}>
      <div>
        {eyebrow && <p className={styles.eyebrow}>{eyebrow}</p>}
        <h1>{title}</h1>
        {text && <p className={styles.muted}>{text}</p>}
      </div>
      <div className={styles.actions}>{children}</div>
    </header>
  );
}
function Field({ label, children, help }: { label: string; children: ReactNode; help?: string }) {
  return (
    <label className={styles.field}>
      <span>{label}</span>
      {children}
      {help && <small>{help}</small>}
    </label>
  );
}
function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={styles.panel}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

function Login({ onLogin, expired }: { onLogin: (u: User) => void; expired: boolean }) {
  const [login, setLogin] = useState('operator');
  const [password, setPassword] = useState('');
  const action = useAction();
  function submit(e: FormEvent) {
    e.preventDefault();
    void action.act(async () => {
      const user = await api<User>('/auth/login', 'POST', { login, password });
      setPassword('');
      onLogin(user);
    });
  }
  return (
    <main className={styles.login}>
      <section className={styles.loginStory}>
        <Link className={styles.brand} to="/">
          ◈ <span>ContractLab</span>
        </Link>
        <div>
          <p className={styles.eyebrow}>Уверенность перед релизом</p>
          <h1>
            Контракт — обещание.
            <br />
            Проверьте, что изменилось.
          </h1>
          <p>
            Сопоставьте схемы, реальные ответы и ожидания доступа в одном воспроизводимом отчёте.
          </p>
          <div className={styles.pillars}>
            <span>OpenAPI</span>
            <span>Парные запросы</span>
            <span>Матрица доступа</span>
          </div>
        </div>
        <small>Self-hosted · синтетические данные · без внешнего AI</small>
      </section>
      <section className={styles.loginForm}>
        <div>
          <p className={styles.eyebrow}>Рабочее пространство</p>
          <h2>Войти в ContractLab</h2>
          <p className={styles.muted}>Учётную запись создаёт администратор установки.</p>
          {expired && <p role="status">Сессия истекла. Войдите снова.</p>}
          <ErrorPanel error={action.error} />
          <form onSubmit={submit}>
            <fieldset disabled={action.busy}>
              <Field label="Логин">
                <input
                  value={login}
                  onChange={(e) => setLogin(e.target.value)}
                  autoComplete="username"
                  required
                  maxLength={100}
                />
              </Field>
              <Field label="Пароль">
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  required
                  maxLength={500}
                />
              </Field>
              <button className={styles.primary} type="submit">
                {action.busy ? 'Входим…' : 'Войти'}
              </button>
            </fieldset>
          </form>
          <p className={styles.fine}>
            Секреты целей хранятся зашифрованными. В отчётах доступны только очищенные
            доказательства.
          </p>
        </div>
      </section>
    </main>
  );
}

function App() {
  const [user, setUser] = useState<User | null>();
  const [expired, setExpired] = useState(false);
  const [tick, setTick] = useState(0);
  const [installation, setInstallation] = useState<Installation | null>(null);
  const [menu, setMenu] = useState(false);
  const [mobile, setMobile] = useState(window.matchMedia('(max-width:800px)').matches);
  const menuButton = useRef<HTMLButtonElement>(null);
  const sidebar = useRef<HTMLElement>(null);
  const navigate = useNavigate();
  const projectId = location.pathname.match(/^\/p\/([^/]+)/)?.[1];
  const [projects, setProjects] = useState<Project[]>([]);
  function accept(user: User) {
    configureAuth(user.csrf, () => {
      setUser(null);
      setExpired(true);
    });
    setUser(user);
  }
  useEffect(() => {
    api<User>('/auth/me')
      .then(accept)
      .catch(() => setUser(null));
  }, []);
  useEffect(() => {
    if (user) {
      api<{ items: Project[] }>('/projects')
        .then((p) => setProjects(p.items))
        .catch(() => {});
      api<Installation>('/installation')
        .then(setInstallation)
        .catch(() => {});
    }
  }, [user, tick]);
  useEffect(() => {
    const query = window.matchMedia('(max-width:800px)');
    const update = () => setMobile(query.matches);
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);
  useEffect(() => {
    if (menu && mobile) sidebar.current?.querySelector<HTMLElement>('a,select,button')?.focus();
  }, [menu, mobile]);
  function drawerKey(event: React.KeyboardEvent<HTMLElement>) {
    if (!mobile || !menu) return;
    if (event.key === 'Escape') {
      setMenu(false);
      menuButton.current?.focus();
    }
    if (event.key === 'Tab') {
      const links = [
        ...(sidebar.current?.querySelectorAll<HTMLElement>('a,button:not([disabled]),select') ||
          []),
      ];
      const first = links[0],
        last = links.at(-1);
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      }
      if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    }
  }
  async function logout() {
    try {
      await api('/auth/logout', 'POST');
      setUser(null);
    } catch {
      setExpired(true);
      setUser(null);
    }
  }
  if (user === undefined) return <Loading />;
  if (!user) return <Login onLogin={accept} expired={expired} />;
  return (
    <Context.Provider value={{ tick, refresh: () => setTick((x) => x + 1), logout, installation }}>
      <a className={styles.skip} href="#main">
        К основному содержимому
      </a>
      <div className={styles.shell}>
        <aside
          ref={sidebar}
          inert={mobile && !menu}
          onKeyDown={drawerKey}
          className={`${styles.sidebar} ${menu ? styles.open : ''}`}
        >
          <Link className={styles.brand} to="/projects" onClick={() => setMenu(false)}>
            ◈ <span>ContractLab</span>
          </Link>
          <p className={styles.sideLabel}>Рабочее пространство</p>
          <label className={styles.projectSelect}>
            <span className={styles.sr}>Выбрать проект</span>
            <select
              value={projectId || ''}
              onChange={(e) => {
                navigate(e.target.value ? `/p/${e.target.value}/overview` : '/projects');
                setMenu(false);
              }}
            >
              <option value="">Все проекты</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                  {p.archived_at ? ' · архив' : ''}
                </option>
              ))}
            </select>
          </label>
          <nav aria-label="Основная навигация">
            <NavLink to="/projects" onClick={() => setMenu(false)}>
              ▦ Все проекты
            </NavLink>
            {projectId &&
              [
                ['overview', '◫', 'Обзор'],
                ['contracts', '≋', 'Контракты'],
                ['environments', '⊡', 'Среды и actors'],
                ['scenarios', '⊞', 'Сценарии'],
                ['runs', '◷', 'Прогоны'],
                ['settings', '⚙', 'Настройки'],
              ].map(([path, icon, label]) => (
                <NavLink key={path} to={`/p/${projectId}/${path}`} onClick={() => setMenu(false)}>
                  <span aria-hidden="true">{icon}</span> {label}
                </NavLink>
              ))}
          </nav>
          <div className={styles.sidebarBottom}>
            <div className={styles.localNote}>
              <strong>Локальная установка</strong>
              <span>
                {installation?.mode === 'demo' ? 'Демонстрационный режим' : 'Тестовая среда'}
              </span>
            </div>
            <span>{user.login}</span>
            <button onClick={() => void logout()}>Выйти</button>
          </div>
        </aside>
        <div className={styles.workspace}>
          <div className={styles.topbar}>
            <button
              ref={menuButton}
              className={styles.menuButton}
              onClick={() => setMenu(!menu)}
              aria-expanded={menu}
              aria-label="Меню навигации"
            >
              ☰
            </button>
            <span>
              Проверка API <span aria-hidden="true">/</span>{' '}
              {projects.find((p) => p.id === projectId)?.name || 'Проекты'}
            </span>
            <span className={styles.version}>v{installation?.version || '0.1.0'} · GET-only</span>
          </div>
          <main id="main" className={styles.main}>
            <Routes>
              <Route path="/projects" element={<Projects />} />
              <Route path="/p/:id/overview" element={<Overview />} />
              <Route path="/p/:id/contracts" element={<Contracts />} />
              <Route path="/p/:id/environments" element={<Environments />} />
              <Route path="/p/:id/scenarios" element={<Scenarios />} />
              <Route path="/p/:id/runs" element={<Runs />} />
              <Route path="/p/:id/settings" element={<SettingsPage />} />
              <Route path="/p/:id/run/:runId" element={<RunDetail />} />
              <Route path="*" element={<Navigate to="/projects" replace />} />
            </Routes>
          </main>
          <footer className={styles.footer}>
            ContractLab проверяет заданный набор сценариев. Результат не подтверждает отсутствие
            всех регрессий и уязвимостей.
          </footer>
        </div>
      </div>
    </Context.Provider>
  );
}

function Projects() {
  const data = useLoad<{ items: Project[]; total: number }>('/projects');
  const [name, setName] = useState('');
  const action = useAction();
  const { refresh, installation } = useContext(Context);
  const navigate = useNavigate();
  return (
    <>
      <PageTitle
        eyebrow="Рабочее пространство"
        title="Ваши проекты"
        text="От схемы до объяснимого решения о релизе."
      />
      {data.loading && <Loading />}
      <ErrorPanel error={data.error || action.error} />
      <div className={styles.projectGrid}>
        {data.data?.items.map((p) => (
          <Link className={styles.projectCard} key={p.id} to={`/p/${p.id}/overview`}>
            <span className={styles.projectIcon} aria-hidden="true">
              ◈
            </span>
            <h2>{p.name}</h2>
            <p className={styles.muted}>
              {p.archived_at ? 'Архивный проект' : 'Контракты · поведение · доступ'}
            </p>
            <small>Создан {date(p.created_at)}</small>
          </Link>
        ))}
      </div>
      {data.data?.items.length === 0 && (
        <Empty title="Начнём с первого проекта">
          <p>Создайте пустой проект или исследуйте синтетический Orders API.</p>
        </Empty>
      )}
      <div className={styles.columns}>
        <Panel title="Новый проект">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void action.act(async () => {
                const p = await api<Project>('/projects', 'POST', { name });
                setName('');
                refresh();
                navigate(`/p/${p.id}/overview`);
              });
            }}
          >
            <fieldset disabled={action.busy}>
              <Field label="Название проекта">
                <input
                  required
                  maxLength={120}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Например, Billing API"
                />
              </Field>
              <button type="submit" className={styles.primary}>
                Создать проект
              </button>
            </fieldset>
          </form>
        </Panel>
        {installation?.mode === 'demo' && (
          <Panel title="Посмотреть на знакомом примере">
            <p>
              Две версии Orders API, намеренные дефекты и заданные роли Alice / Bob / admin. Все
              данные синтетические.
            </p>
            <button
              disabled={action.busy}
              onClick={() =>
                void action.act(async () => {
                  const p = await api<Project>('/demo-project', 'POST');
                  refresh();
                  navigate(`/p/${p.id}/overview`);
                })
              }
            >
              Создать демо-проект
            </button>
          </Panel>
        )}
      </div>
    </>
  );
}

function Overview() {
  const { id } = useParams();
  const project = useLoad<Project>(`/projects/${id}`);
  const configs = useLoad<Revision[]>(`/projects/${id}/configurations`);
  const specs = useLoad<Spec[]>(`/projects/${id}/specs`);
  const envs = useLoad<Environment[]>(`/projects/${id}/environments`);
  const latest = project.data?.latest_run;
  return (
    <>
      <PageTitle
        eyebrow="Обзор проекта"
        title={project.data?.name || 'Проект'}
        text="Три независимых уровня проверки — один воспроизводимый результат."
      >
        <Link className={styles.primary} to={`/p/${id}/runs`}>
          Новый прогон
        </Link>
      </PageTitle>
      <ErrorPanel error={project.error || configs.error} />
      {project.loading && <Loading />}
      {project.data?.archived_at && (
        <div className={styles.warning}>
          Проект архивирован. История доступна для чтения, новые прогоны запрещены.
        </div>
      )}
      <div className={styles.heroPanel}>
        <div>
          <p className={styles.eyebrow}>Последняя проверка</p>
          {latest ? (
            <>
              <Gate gate={latest.gate} status={latest.status} />
              <h2>
                {latest.coverage.executed} из {latest.coverage.selected} случаев выполнено
              </h2>
              <p className={styles.muted}>
                {date(latest.created_at)} · {latest.id.slice(0, 8)}
              </p>
              <Link to={`/p/${id}/run/${latest.id}`}>Открыть отчёт</Link>
            </>
          ) : (
            <>
              <h2>Релиз ещё не проверяли</h2>
              <p className={styles.muted}>
                Сначала подготовьте контракты, среды и сценарии.
                <br />
                Показатели появятся после первого настоящего прогона.
              </p>
            </>
          )}
        </div>
        <div className={styles.pipeline}>
          <span>≋ Контракт</span>
          <span>⇄ Поведение</span>
          <span>⊙ Доступ</span>
          <strong>Объяснимый отчёт</strong>
        </div>
      </div>
      <div className={styles.threeColumns}>
        {[
          [
            'Контракты',
            `${specs.data?.length || 0} ревизий спецификаций`,
            'contracts',
            'Загрузите baseline и candidate. Увидите изменения и границы поддержанного OpenAPI.',
          ],
          [
            'Среды',
            `${envs.data?.length || 0} ревизий сред`,
            'environments',
            'Выберите разрешённые цели и задайте отдельные credentials для actors.',
          ],
          [
            'Сценарии',
            `${configs.data?.length || 0} ревизий конфигурации`,
            'scenarios',
            'Настройте фикстуры, проверки доступа и правила для динамических полей.',
          ],
        ].map(([title, count, path, description]) => (
          <section key={path} className={styles.panel}>
            <p className={styles.eyebrow}>{count}</p>
            <h2>{title}</h2>
            <p className={styles.muted}>{description}</p>
            <Link to={`/p/${id}/${path}`}>Настроить</Link>
          </section>
        ))}
      </div>
      <Panel title="Как читать результат">
        <div className={styles.threeColumns}>
          <div>
            <h3>Контракт</h3>
            <p>
              Что новая версия обещает старому клиенту. Статический diff не проверяет живой API.
            </p>
          </div>
          <div>
            <h3>Поведение</h3>
            <p>
              Один логический запрос выполняется в двух средах. Сравниваются статус, схема и
              значения.
            </p>
          </div>
          <div>
            <h3>Доступ</h3>
            <p>
              Проверяется ваша матрица actors и владельцев. Права не выводятся из схемы
              автоматически.
            </p>
          </div>
        </div>
      </Panel>
    </>
  );
}

function SpecSelect({
  label,
  value,
  onChange,
  specs,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  specs: Spec[];
}) {
  return (
    <Field label={label}>
      <select required value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Выберите ревизию</option>
        {specs.map((s) => (
          <option key={s.id} value={s.id}>
            {s.label} · {s.hash.slice(0, 8)}
          </option>
        ))}
      </select>
    </Field>
  );
}
function Findings({ findings }: { findings: Finding[] }) {
  const [selected, setSelected] = useState<number | null>(null);
  return (
    <>
      {findings.length ? (
        <div className={styles.tableScroll}>
          <table>
            <thead>
              <tr>
                <th>Категория</th>
                <th>Операция / правило</th>
                <th>Объяснение</th>
                <th>Детали</th>
              </tr>
            </thead>
            <tbody>
              {findings.map((f, i) => (
                <tr key={i}>
                  <td>
                    <span
                      className={`${styles.badge} ${f.accepted_reason ? styles.pending : f.severity === 'warning' ? styles.pending : styles.regression}`}
                    >
                      {f.accepted_reason ? 'Принято' : titles[f.category] || f.category}
                    </span>
                  </td>
                  <td>
                    <code>{f.operation}</code>
                    <small className={styles.block}>
                      {f.rule_id} · {f.side}
                    </small>
                  </td>
                  <td>
                    {f.message}
                    <code className={styles.block}>{f.pointer || '/'}</code>
                  </td>
                  <td>
                    <button
                      onClick={() => setSelected(selected === i ? null : i)}
                      aria-expanded={selected === i}
                    >
                      Детали
                    </button>
                    {selected === i && (
                      <div className={styles.detail}>
                        <strong>{f.severity}</strong>
                        <p>
                          {f.accepted_reason ||
                            'Находка учитывается при формировании итогового gate.'}
                        </p>
                        {f.case_id && (
                          <p>
                            Case: <code>{f.case_id}</code>
                          </p>
                        )}
                        <p>
                          Воспроизведение: replay сохранённого manifest через UI или CLI.
                          Credentials подставляются из actor slots.
                        </p>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>Находок нет. Полнота и режим проверки указаны в сводке.</p>
      )}
    </>
  );
}
export function ReportSummary({ report }: { report: Report }) {
  return (
    <>
      <div className={styles.reportSummary}>
        <div>
          <Gate gate={report.gate} status={report.status} />
          <p>
            {report.mode === 'contract-only'
              ? 'Только статический анализ · поведение и доступ не проверялись'
              : 'Контракт, поведение и заданные ожидания доступа'}
          </p>
        </div>
        <div className={styles.counts}>
          <div>
            <strong>{report.coverage.selected}</strong>
            <span>Выбрано</span>
          </div>
          <div>
            <strong>{report.coverage.executed}</strong>
            <span>Выполнено</span>
          </div>
          <div>
            <strong>{report.coverage.skipped}</strong>
            <span>Пропущено</span>
          </div>
          <div>
            <strong>{report.coverage.errors}</strong>
            <span>Ошибок</span>
          </div>
        </div>
      </div>
      {report.stop_reason && (
        <div className={styles.warning}>
          Причина остановки: <code>{report.stop_reason}</code>
        </div>
      )}
      {report.baseline_defect && (
        <div className={styles.warning}>
          Baseline нарушает контракт или заданные ожидания. Сравнение неполное.
        </div>
      )}
    </>
  );
}

function Contracts() {
  const { id } = useParams();
  const { refresh } = useContext(Context);
  const data = useLoad<Spec[]>(`/projects/${id}/specs`);
  const [baseline, setBaseline] = useState('');
  const [candidate, setCandidate] = useState('');
  const [report, setReport] = useState<Report>();
  const action = useAction();
  async function upload(file: File | undefined, side: string) {
    if (!file) return;
    await action.act(async () => {
      const form = new FormData();
      form.append('file', file);
      const spec = await api<Spec>(`/projects/${id}/specs`, 'POST', form);
      if (side === 'baseline') setBaseline(spec.id);
      else setCandidate(spec.id);
      refresh();
      action.setNotice('Спецификация проверена и сохранена как неизменяемая ревизия.');
    });
  }
  return (
    <>
      <PageTitle
        eyebrow="OpenAPI 3.0.x"
        title="Контракты"
        text="Проверьте обещания новой версии до первого HTTP-запроса."
      />
      <ErrorPanel error={data.error || action.error} />
      <p className={styles.notice} role="status">
        {action.notice}
      </p>
      <div className={styles.warning}>
        Используйте синтетические схемы без токенов и персональных данных. Внешние ссылки,
        рекурсивные схемы и неподдержанные конструкции не исполняются.
      </div>
      <div className={styles.columns}>
        {[
          ['baseline', 'Baseline', baseline, setBaseline],
          ['candidate', 'Candidate', candidate, setCandidate],
        ].map(([side, label, value, setter]) => (
          <section className={styles.panel} key={String(side)}>
            <p className={styles.eyebrow}>
              {side === 'baseline' ? 'Текущая версия' : 'Версия перед релизом'}
            </p>
            <h2>{String(label)}</h2>
            <SpecSelect
              label={`Ревизия ${label}`}
              value={String(value)}
              onChange={setter as (v: string) => void}
              specs={data.data || []}
            />
            <Field label={`Загрузить ${label}`} help="JSON или YAML · до 2 МиБ">
              <input
                type="file"
                accept=".json,.yaml,.yml"
                disabled={action.busy}
                onChange={(e) => {
                  void upload(e.target.files?.[0], String(side));
                  e.target.value = '';
                }}
              />
            </Field>
          </section>
        ))}
      </div>
      <button
        className={styles.primary}
        disabled={!baseline || !candidate || action.busy}
        onClick={() =>
          void action.act(async () =>
            setReport(
              await api<Report>(`/projects/${id}/contract-diffs`, 'POST', {
                baseline_spec: baseline,
                candidate_spec: candidate,
              }),
            ),
          )
        }
      >
        {action.busy ? 'Анализируем…' : 'Сравнить контракты'}
      </button>
      {report && (
        <section className={styles.panel}>
          <h2>Результат статического анализа</h2>
          <ReportSummary report={report} />
          <Findings findings={report.findings} />
        </section>
      )}
      <Panel title="Ревизии и покрытие">
        {data.loading ? (
          <Loading />
        ) : (
          data.data?.map((s) => (
            <details key={s.id} className={styles.revision}>
              <summary>
                {s.label} <code>{s.hash.slice(0, 12)}</code>
              </summary>
              <ul>
                {Object.entries(s.support).map(([operation, reasons]) => (
                  <li key={operation}>
                    <code>{operation}</code> ·{' '}
                    {reasons.length ? `Не исполняется: ${reasons.join(', ')}` : 'Поддерживается'}
                  </li>
                ))}
              </ul>
            </details>
          ))
        )}
      </Panel>
    </>
  );
}

function Environments() {
  const { id } = useParams();
  const { refresh, installation } = useContext(Context);
  const envs = useLoad<Environment[]>(`/projects/${id}/environments`);
  const credentials = useLoad<Credential[]>(`/projects/${id}/credentials`);
  const action = useAction();
  const [label, setLabel] = useState('');
  const [url, setUrl] = useState('');
  const [auth, setAuth] = useState('bearer');
  const [header, setHeader] = useState('Authorization');
  const [env, setEnv] = useState('');
  const [actor, setActor] = useState('alice');
  const [secret, setSecret] = useState('');
  return (
    <>
      <PageTitle
        eyebrow="Конфигурация"
        title="Среды и actors"
        text="Credentials отдельны для каждой среды и роли тестируемого API."
      />
      <ErrorPanel error={action.error || envs.error || credentials.error} />
      <p role="status" className={styles.notice}>
        {action.notice}
      </p>
      <div className={styles.columns}>
        <Panel title="Добавить ревизию среды">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void action.act(async () => {
                await api(`/projects/${id}/environments`, 'POST', {
                  label,
                  base_url: url,
                  auth_mode: auth,
                  auth_header: header,
                });
                refresh();
                action.setNotice(
                  'Новая ревизия среды сохранена. Соединение с целью ещё не проверялось.',
                );
              });
            }}
          >
            <fieldset disabled={action.busy}>
              <Field label="Название">
                <input
                  required
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  maxLength={100}
                />
              </Field>
              <Field label="Разрешённый base URL">
                <input
                  required
                  type="url"
                  list="allowed-targets"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                />
                <datalist id="allowed-targets">
                  {installation?.allowed_targets.map((u) => (
                    <option value={u} key={u} />
                  ))}
                </datalist>
              </Field>
              <Field label="Аутентификация цели">
                <select value={auth} onChange={(e) => setAuth(e.target.value)}>
                  <option value="bearer">Bearer token</option>
                  <option value="api-key">API key в заголовке</option>
                  <option value="none">Без аутентификации</option>
                </select>
              </Field>
              {auth === 'api-key' && (
                <Field label="Имя заголовка">
                  <input required value={header} onChange={(e) => setHeader(e.target.value)} />
                </Field>
              )}
              <button className={styles.primary}>Сохранить среду</button>
            </fieldset>
          </form>
        </Panel>
        <Panel title="Записать actor credential">
          <p className={styles.muted}>
            Значение доступно только при записи. Замена создаёт новую ревизию; старые snapshots не
            меняются.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const value = secret;
              setSecret('');
              void action.act(async () => {
                await api(`/projects/${id}/credentials`, 'POST', {
                  environment_id: env,
                  actor,
                  value,
                });
                refresh();
                action.setNotice('Credential зашифрован и сохранён. Значение очищено из формы.');
              });
            }}
          >
            <fieldset disabled={action.busy}>
              <Field label="Среда">
                <select value={env} onChange={(e) => setEnv(e.target.value)} required>
                  <option value="">Выберите среду</option>
                  {envs.data?.map((x) => (
                    <option value={x.id} key={x.id}>
                      {x.label} · {x.id.slice(0, 8)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Actor">
                <input
                  required
                  value={actor}
                  onChange={(e) => setActor(e.target.value)}
                  pattern="[a-zA-Z0-9_-]{1,50}"
                />
              </Field>
              <Field label="Токен / API key">
                <input
                  required
                  type="password"
                  autoComplete="off"
                  value={secret}
                  onChange={(e) => setSecret(e.target.value)}
                  maxLength={8192}
                />
              </Field>
              <button className={styles.primary}>Записать credential</button>
            </fieldset>
          </form>
        </Panel>
      </div>
      <Panel title="Ревизии сред">
        {envs.data?.length ? (
          envs.data.map((x) => (
            <div key={x.id} className={styles.listRow}>
              <div>
                <strong>{x.label}</strong>
                <code className={styles.block}>{x.base_url}</code>
              </div>
              <span>{x.auth_mode}</span>
            </div>
          ))
        ) : (
          <p>Среды ещё не добавлены.</p>
        )}
      </Panel>
      <Panel title="Actors и состояние credentials">
        <div className={styles.tableScroll}>
          <table>
            <thead>
              <tr>
                <th>Actor</th>
                <th>Среда</th>
                <th>Ревизия</th>
                <th>Состояние</th>
                <th>Действие</th>
              </tr>
            </thead>
            <tbody>
              {credentials.data?.map((c) => (
                <tr key={c.id}>
                  <td>{c.actor}</td>
                  <td>{envs.data?.find((e) => e.id === c.environment_id)?.label}</td>
                  <td>
                    <code>{c.id.slice(0, 8)}</code>
                  </td>
                  <td>{c.revoked_at ? 'Отозван' : 'Секрет настроен'}</td>
                  <td>
                    <button
                      disabled={!!c.revoked_at || action.busy}
                      onClick={() => {
                        if (
                          confirm(
                            'Отозвать эту ревизию? Новые запросы и replay с ней будут запрещены.',
                          )
                        )
                          void action.act(async () => {
                            await api(`/projects/${id}/credentials/${c.id}/revoke`, 'POST');
                            refresh();
                          });
                      }}
                    >
                      Отозвать
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </>
  );
}

function parseDraft(text: string): Config {
  const value: unknown = JSON.parse(text);
  if (!value || typeof value !== 'object')
    throw new Error('Конфигурация должна быть JSON-объектом');
  const data = value as Record<string, unknown>;
  for (const key of ['operations', 'manual_cases', 'ignore', 'sort', 'exceptions'])
    if (!Array.isArray(data[key])) throw new Error(`Поле ${key} должно быть массивом`);
  for (const key of [
    'label',
    'baseline_spec',
    'candidate_spec',
    'baseline_environment',
    'candidate_environment',
  ])
    if (typeof data[key] !== 'string') throw new Error(`Поле ${key} должно быть строкой`);
  for (const key of ['credentials', 'fixtures'])
    if (!data[key] || typeof data[key] !== 'object' || Array.isArray(data[key]))
      throw new Error(`Поле ${key} должно быть объектом`);
  return data as unknown as Config;
}

function Scenarios() {
  const { id } = useParams();
  const { refresh } = useContext(Context);
  const configs = useLoad<Revision[]>(`/projects/${id}/configurations`);
  const specs = useLoad<Spec[]>(`/projects/${id}/specs`);
  const envs = useLoad<Environment[]>(`/projects/${id}/environments`);
  const credentials = useLoad<Credential[]>(`/projects/${id}/credentials`);
  const action = useAction();
  const [draft, setDraft] = useState<Config>();
  const [json, setJson] = useState('');
  const [preview, setPreview] = useState<{ max_cases: number; max_requests: number }>();
  const navigate = useNavigate();
  function update(value: Config) {
    setDraft(value);
    setJson(JSON.stringify(value, null, 2));
    setPreview(undefined);
    localStorage.setItem('contractlab-draft-' + id, JSON.stringify(value));
  }
  function choose(value: string) {
    const revision = configs.data?.find((c) => c.id === value);
    if (revision) update(revision.payload);
  }
  function create() {
    const saved = localStorage.getItem('contractlab-draft-' + id);
    if (saved) {
      try {
        update(parseDraft(saved));
        return;
      } catch {
        /* corrupt local draft can be replaced */
      }
    }
    update({
      schema_version: 1,
      label: 'Проверка релиза',
      baseline_spec: '',
      candidate_spec: '',
      baseline_environment: '',
      candidate_environment: '',
      credentials: { baseline: {}, candidate: {} },
      operations: [],
      manual_cases: [],
      fixtures: {},
      ignore: [],
      sort: [],
      exceptions: [],
      seed: 42,
      max_cases: 320,
    });
  }
  const mutate = (value: Partial<Config>) => draft && update({ ...draft, ...value });
  return (
    <>
      <PageTitle
        eyebrow="Неизменяемые snapshots"
        title="Сценарии проверки"
        text="Один логический набор для двух сред. Preflight не выполняет DNS или HTTP."
      >
        <button onClick={create}>Новая конфигурация / черновик</button>
      </PageTitle>
      <ErrorPanel error={configs.error || action.error} />
      <p role="status" className={styles.notice}>
        {action.notice}
      </p>
      <Panel title="Сохранённые ревизии">
        <Field label="Редактировать копию конфигурации">
          <select defaultValue="" onChange={(e) => choose(e.target.value)}>
            <option value="">Выберите ревизию</option>
            {configs.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.payload.label} · {c.hash.slice(0, 8)}
              </option>
            ))}
          </select>
        </Field>
      </Panel>
      {draft ? (
        <form onSubmit={(e) => e.preventDefault()}>
          <fieldset disabled={action.busy}>
            <Panel title="Контракты и среды">
              <Field label="Название конфигурации">
                <input
                  value={draft.label}
                  onChange={(e) => mutate({ label: e.target.value })}
                  maxLength={100}
                />
              </Field>
              <div className={styles.columns}>
                {(['baseline', 'candidate'] as const).map((side) => (
                  <div key={side}>
                    <SpecSelect
                      label={`${side}: спецификация`}
                      specs={specs.data || []}
                      value={draft[`${side}_spec`]}
                      onChange={(v) => mutate({ [`${side}_spec`]: v })}
                    />
                    <Field label={`${side}: среда`}>
                      <select
                        value={draft[`${side}_environment`]}
                        onChange={(e) => mutate({ [`${side}_environment`]: e.target.value })}
                      >
                        <option value="">Выберите среду</option>
                        {envs.data?.map((x) => (
                          <option key={x.id} value={x.id}>
                            {x.label} · {x.id.slice(0, 8)}
                          </option>
                        ))}
                      </select>
                    </Field>
                  </div>
                ))}
              </div>
            </Panel>
            <Panel title="Выбранные GET-операции">
              {Object.entries(
                specs.data?.find((s) => s.id === draft.baseline_spec)?.support || {},
              ).map(([name, reasons]) => {
                const path = name.replace(/^GET /, '');
                const selected = draft.operations.find((o) => o.path === path);
                return (
                  <div className={styles.operationRow} key={name}>
                    <label>
                      <input
                        type="checkbox"
                        disabled={reasons.length > 0 || !name.startsWith('GET ')}
                        checked={!!selected}
                        onChange={(e) =>
                          mutate({
                            operations: e.target.checked
                              ? [
                                  ...draft.operations,
                                  {
                                    method: 'GET',
                                    path,
                                    actor: 'alice',
                                    path_parameters: {},
                                    positive: 2,
                                    negative: 1,
                                  },
                                ]
                              : draft.operations.filter((o) => o.path !== path),
                          })
                        }
                      />{' '}
                      <code>{name}</code>
                    </label>
                    {reasons.length > 0 && <small>{reasons.join(', ')}</small>}
                    {selected && (
                      <div className={styles.inline}>
                        <Field label={`Позитивных ${path}`}>
                          <input
                            type="number"
                            min={0}
                            max={10}
                            value={selected.positive}
                            onChange={(e) =>
                              mutate({
                                operations: draft.operations.map((o) =>
                                  o.path === path ? { ...o, positive: +e.target.value } : o,
                                ),
                              })
                            }
                          />
                        </Field>
                        <Field label={`Негативных ${path}`}>
                          <input
                            type="number"
                            min={0}
                            max={5}
                            value={selected.negative}
                            onChange={(e) =>
                              mutate({
                                operations: draft.operations.map((o) =>
                                  o.path === path ? { ...o, negative: +e.target.value } : o,
                                ),
                              })
                            }
                          />
                        </Field>
                      </div>
                    )}
                  </div>
                );
              })}
              <p className={styles.muted}>
                Для path IDs задайте fixture mappings и известный успешный manual case в расширенной
                конфигурации ниже.
              </p>
            </Panel>
            <Panel title="Credentials actors">
              <div className={styles.columns}>
                {(['baseline', 'candidate'] as const).map((side) => (
                  <div key={side}>
                    <h3>{side}</h3>
                    {['alice', 'bob', 'admin'].map((actor) => (
                      <Field key={actor} label={`${side}: ${actor}`}>
                        <select
                          value={draft.credentials[side]?.[actor] || ''}
                          onChange={(e) => {
                            const values = { ...draft.credentials[side] };
                            if (e.target.value) values[actor] = e.target.value;
                            else delete values[actor];
                            mutate({ credentials: { ...draft.credentials, [side]: values } });
                          }}
                        >
                          <option value="">Не настроен / не используется</option>
                          {credentials.data
                            ?.filter(
                              (c) =>
                                c.environment_id === draft[`${side}_environment`] &&
                                c.actor === actor &&
                                !c.revoked_at,
                            )
                            .map((c) => (
                              <option value={c.id} key={c.id}>
                                {c.actor} · {c.id.slice(0, 8)}
                              </option>
                            ))}
                        </select>
                      </Field>
                    ))}
                  </div>
                ))}
              </div>
            </Panel>
            <Panel title="Фикстуры, матрица доступа и правила">
              <p>
                Расширенная декларативная конфигурация: <code>fixtures</code> сопоставляет
                логические IDs; <code>manual_cases</code> задаёт actor, expected_status и
                owner_pointer; <code>ignore</code> — точный указатель и причину. Код и выражения не
                исполняются.
              </p>
              <details>
                <summary>Пример проверки доступа</summary>
                <pre>
                  {JSON.stringify(
                    {
                      fixtures: { 'alice-order': { baseline: 'b-100', candidate: 'c-900' } },
                      manual_cases: [
                        {
                          method: 'GET',
                          path: '/orders/{id}',
                          actor: 'bob',
                          path_parameters: { id: '$fixture:alice-order' },
                          expected_status: 403,
                          access: true,
                        },
                      ],
                    },
                    null,
                    2,
                  )}
                </pre>
              </details>
              <Field
                label="JSON конфигурации"
                help="Изменения JSON применяются отдельной кнопкой. Токены здесь не хранятся — только revision IDs."
              >
                <textarea
                  className={styles.codeEditor}
                  value={json}
                  onChange={(e) => {
                    setJson(e.target.value);
                    setPreview(undefined);
                  }}
                  spellCheck={false}
                  rows={18}
                />
              </Field>
              <button
                type="button"
                onClick={() =>
                  void action.act(async () => {
                    update(parseDraft(json));
                    action.setNotice('JSON применён к форме. Выполните preflight для проверки.');
                  })
                }
              >
                Применить JSON
              </button>
            </Panel>
            <div className={styles.stickyActions}>
              <button
                type="button"
                onClick={() =>
                  void action.act(async () => {
                    const value = parseDraft(json);
                    setDraft(value);
                    setPreview(await api(`/projects/${id}/preflight`, 'POST', value));
                  })
                }
              >
                Проверить preflight
              </button>
              <button
                type="button"
                className={styles.primary}
                disabled={!preview}
                onClick={() =>
                  void action.act(async () => {
                    await api(`/projects/${id}/configurations`, 'POST', parseDraft(json));
                    localStorage.removeItem('contractlab-draft-' + id);
                    refresh();
                    navigate(`/p/${id}/runs`);
                  })
                }
              >
                Сохранить новую ревизию
              </button>
              {preview && (
                <span role="status">
                  До {preview.max_cases} случаев / {preview.max_requests} запросов. Связь ещё не
                  проверялась.
                </span>
              )}
            </div>
          </fieldset>
        </form>
      ) : (
        <Empty title="Выберите основу проверки">
          <p>Откройте сохранённую ревизию или создайте новую конфигурацию.</p>
        </Empty>
      )}
    </>
  );
}

function Runs() {
  const { id } = useParams();
  const { refresh } = useContext(Context);
  const [offset, setOffset] = useState(0);
  const [gate, setGate] = useState('');
  const runs = useLoad<{ items: Run[]; total: number }>(
    `/projects/${id}/runs?offset=${offset}&limit=20${gate ? '&gate=' + gate : ''}`,
  );
  const configs = useLoad<Revision[]>(`/projects/${id}/configurations`);
  const [config, setConfig] = useState('');
  const [preview, setPreview] = useState<{ max_cases: number; max_requests: number }>();
  const key = useRef(crypto.randomUUID());
  const action = useAction();
  const navigate = useNavigate();
  useEffect(() => {
    if (!runs.data?.items.some(active)) return;
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer);
  }, [runs.data, refresh]);
  return (
    <>
      <PageTitle
        eyebrow="История и запуск"
        title="Прогоны"
        text="Каждый прогон сохраняет snapshot, набор запросов и свой исторический gate."
      />
      <ErrorPanel error={action.error || runs.error} />
      <Panel title="Новая проверка релиза">
        <Field label="Ревизия конфигурации">
          <select
            value={config}
            onChange={(e) => {
              setConfig(e.target.value);
              setPreview(undefined);
              key.current = crypto.randomUUID();
            }}
          >
            <option value="">Выберите snapshot</option>
            {configs.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.payload.label} · {c.hash.slice(0, 8)}
              </option>
            ))}
          </select>
        </Field>
        <div className={styles.actions}>
          <button
            disabled={!config || action.busy}
            onClick={() =>
              void action.act(async () => {
                const revision = configs.data?.find((c) => c.id === config);
                if (revision)
                  setPreview(await api(`/projects/${id}/preflight`, 'POST', revision.payload));
              })
            }
          >
            Проверить preflight
          </button>
          <button
            disabled={!preview || action.busy}
            className={styles.primary}
            onClick={() =>
              void action.act(async () => {
                const run = await api<Run>(
                  `/projects/${id}/runs`,
                  'POST',
                  { configuration_id: config },
                  key.current,
                );
                refresh();
                navigate(`/p/${id}/run/${run.id}`);
              })
            }
          >
            {action.busy ? 'Подготавливаем…' : 'Запустить проверку'}
          </button>
        </div>
        {preview && (
          <p role="status">
            Preflight пройден · GET-only · до {preview.max_cases} случаев / {preview.max_requests}{' '}
            запросов. DNS, TLS и доступность целей проверит worker.
          </p>
        )}
      </Panel>
      <section className={styles.panel}>
        <div className={styles.sectionHead}>
          <h2>История прогонов</h2>
          <Field label="Итог">
            <select
              value={gate}
              onChange={(e) => {
                setGate(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">Все результаты</option>
              <option value="pass">Пройдена</option>
              <option value="regression">Изменения</option>
              <option value="incomplete">Неполная</option>
              <option value="cancelled">Отменено</option>
            </select>
          </Field>
        </div>
        {runs.loading && !runs.data && <Loading />}
        {runs.data?.items.length ? (
          <div className={styles.tableScroll}>
            <table>
              <thead>
                <tr>
                  <th>Прогон</th>
                  <th>Результат</th>
                  <th>Покрытие</th>
                  <th>Создан</th>
                </tr>
              </thead>
              <tbody>
                {runs.data.items.map((run) => (
                  <tr key={run.id}>
                    <td>
                      <Link to={`/p/${id}/run/${run.id}`}>
                        <code>{run.id.slice(0, 8)}</code>
                      </Link>
                      {run.parent_run_id && (
                        <small className={styles.block}>
                          Replay · {run.parent_run_id.slice(0, 8)}
                        </small>
                      )}
                    </td>
                    <td>
                      <Gate gate={run.gate} status={run.status} />
                    </td>
                    <td>
                      {run.coverage.executed} / {run.coverage.selected}
                    </td>
                    <td>{date(run.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty title="История начнётся с первого прогона">
            <p>Выберите конфигурацию и выполните preflight.</p>
          </Empty>
        )}
        <div className={styles.pagination}>
          <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>
            Предыдущие
          </button>
          <span>{runs.data?.total || 0} прогонов</span>
          <button
            disabled={offset + 20 >= (runs.data?.total || 0)}
            onClick={() => setOffset(offset + 20)}
          >
            Следующие
          </button>
        </div>
      </section>
    </>
  );
}

function RunDetail() {
  const { id, runId } = useParams();
  const { refresh } = useContext(Context);
  const data = useLoad<Run>(`/runs/${runId}`);
  const specs = useLoad<Spec[]>(`/projects/${id}/specs`);
  const [offset, setOffset] = useState(0);
  const cases = useLoad<{ items: Case[] }>(`/runs/${runId}/cases?limit=20&offset=${offset}`);
  const [category, setCategory] = useState('');
  const [candidate, setCandidate] = useState('');
  const action = useAction();
  const navigate = useNavigate();
  const key = useRef(crypto.randomUUID());
  const run = data.data;
  useEffect(() => {
    // Retry on the same parent keeps its key; a child is a new replay intent.
    key.current = crypto.randomUUID();
  }, [runId]);
  useEffect(() => {
    if (!run || !active(run)) return;
    const timer = setInterval(refresh, 2000);
    return () => clearInterval(timer);
  }, [run, refresh]);
  return (
    <>
      <PageTitle
        eyebrow="Проверка релиза"
        title={`Прогон ${runId?.slice(0, 8)}`}
        text={run ? date(run.created_at) + ' · snapshot ' + run.config_id.slice(0, 8) : ''}
      >
        {run && active(run) && (
          <button
            disabled={action.busy}
            onClick={() =>
              void action.act(async () => {
                await api(`/runs/${runId}/cancel`, 'POST');
                refresh();
              })
            }
          >
            Отменить прогон
          </button>
        )}
        {run?.report && (
          <>
            <a className={styles.button} href={`/api/v1/runs/${runId}/export?format=json`}>
              Скачать JSON
            </a>
            <a className={styles.button} href={`/api/v1/runs/${runId}/export?format=html`}>
              Скачать HTML
            </a>
          </>
        )}
      </PageTitle>
      <ErrorPanel error={data.error || action.error} />
      {data.loading && !run && <Loading />}
      {run && (
        <>
          <section className={styles.panel}>
            <ReportSummary
              report={
                run.report || {
                  mode: 'release-check',
                  status: run.status,
                  gate: run.gate,
                  coverage: run.coverage,
                  findings: [],
                }
              }
            />
            {active(run) && (
              <p role="status">
                Worker выполняет сохранённый набор. Статус обновляется каждые 2 секунды.
                Перезагрузка страницы не прерывает прогон.
              </p>
            )}
            {run.parent_run_id && (
              <p>
                Производный прогон · исходный UUID <code>{run.parent_run_id}</code>
              </p>
            )}
            {run.manifest_digest && (
              <details>
                <summary>Целостность набора</summary>
                <p>
                  SHA-256 manifest: <code>{run.manifest_digest}</code>
                </p>
              </details>
            )}
          </section>
          <section className={styles.panel}>
            <div className={styles.sectionHead}>
              <h2>Находки</h2>
              <Field label="Категория находок">
                <select value={category} onChange={(e) => setCategory(e.target.value)}>
                  <option value="">Все категории</option>
                  {Object.entries(titles).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <Findings
              findings={(run.report?.findings || []).filter(
                (f) => !category || f.category === category,
              )}
            />
          </section>
          <Panel title="Запросы и безопасные доказательства">
            <p className={styles.muted}>
              Значения ответов скрыты до сохранения. Сравнение выполнялось по исходным ограниченным
              ответам в памяти.
            </p>
            {cases.data?.items.map((c) => (
              <details key={c.id} className={styles.revision}>
                <summary>
                  <code>{c.operation}</code> · {c.actor} · {c.mode}
                </summary>
                <p>
                  Case <code>{c.stable_id}</code>
                </p>
                <div className={styles.columns}>
                  {c.observations.map((o) => (
                    <div key={o.side}>
                      <h3>
                        {o.side} · {o.status || o.error}
                      </h3>
                      <small>{o.elapsed_ms} мс</small>
                      <pre>{JSON.stringify(o.sample ?? { error: o.error }, null, 2)}</pre>
                    </div>
                  ))}
                </div>
              </details>
            ))}
            <div className={styles.pagination}>
              <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 20))}>
                Предыдущие случаи
              </button>
              <button
                disabled={(cases.data?.items.length || 0) < 20}
                onClick={() => setOffset(offset + 20)}
              >
                Следующие случаи
              </button>
            </div>
          </Panel>
          {!active(run) && (
            <Panel title="Повторить сохранённый набор">
              <p>
                Логические inputs, actors, fixtures и baseline сохраняются. Candidate spec можно
                выбрать явно; новое состояние API задаёт администратор стенда.
              </p>
              <SpecSelect
                label="Новая candidate spec (необязательно)"
                value={candidate}
                onChange={(v) => {
                  setCandidate(v);
                  key.current = crypto.randomUUID();
                }}
                specs={specs.data || []}
              />
              <button
                disabled={action.busy || !run.manifest_digest}
                className={styles.primary}
                onClick={() =>
                  void action.act(async () => {
                    const next = await api<Run>(
                      `/runs/${runId}/replay`,
                      'POST',
                      candidate ? { candidate_spec: candidate } : {},
                      key.current,
                    );
                    refresh();
                    navigate(`/p/${id}/run/${next.id}`);
                  })
                }
              >
                Выполнить replay
              </button>
            </Panel>
          )}
        </>
      )}
    </>
  );
}

function SettingsPage() {
  const { id } = useParams();
  const { refresh, installation } = useContext(Context);
  const project = useLoad<Project>(`/projects/${id}`);
  const tokens =
    useLoad<{ id: string; label: string; expires_at: string; revoked_at: string | null }[]>(
      '/auth/ci-tokens',
    );
  const [name, setName] = useState('');
  const [tokenLabel, setTokenLabel] = useState('CI pipeline');
  const [token, setToken] = useState('');
  const action = useAction();
  const navigate = useNavigate();
  return (
    <>
      <PageTitle
        eyebrow="Управление"
        title="Настройки"
        text="Проект, политика хранения и доступ для CI."
      />
      <ErrorPanel error={action.error || project.error} />
      <p role="status" className={styles.notice}>
        {action.notice}
      </p>
      <Panel title="Название проекта">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void action.act(async () => {
              await api(`/projects/${id}`, 'PATCH', { name });
              refresh();
              action.setNotice('Название проекта обновлено.');
            });
          }}
        >
          <Field label="Новое название">
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={project.data?.name}
              maxLength={120}
            />
          </Field>
          <button disabled={action.busy}>Переименовать</button>
        </form>
      </Panel>
      <Panel title="Хранение результатов">
        <p>
          Терминальная история хранится {installation?.retention_days} дней, не более{' '}
          {installation?.retention_runs} прогонов на проект. Активные прогоны не удаляются.
          Удалённый parent UUID остаётся в lineage дочернего replay.
        </p>
        <p className={styles.muted}>
          Скачанные отчёты находятся под вашим управлением. Retention выполняется локальной
          административной командой.
        </p>
      </Panel>
      <Panel title="Токены CI установки">
        <p>
          CI может читать конфигурацию, запускать проверки и скачивать отчёты. Изменение сред и
          чтение credentials недоступны.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void action.act(async () => {
              const result = await api<{ token: string }>('/auth/ci-tokens', 'POST', {
                label: tokenLabel,
                days: 30,
              });
              setToken(result.token);
              refresh();
            });
          }}
        >
          <Field label="Название CI токена">
            <input
              value={tokenLabel}
              onChange={(e) => setTokenLabel(e.target.value)}
              required
              maxLength={100}
            />
          </Field>
          <button disabled={action.busy}>Создать токен на 30 дней</button>
        </form>
        {token && (
          <div className={styles.warning}>
            <p>Сохраните токен в закрытый secret file. Повторно получить значение нельзя.</p>
            <code>{token}</code>
            <button onClick={() => setToken('')}>Скрыть значение</button>
          </div>
        )}
        <ErrorPanel error={tokens.error} />
        {tokens.data?.map((t) => (
          <div className={styles.listRow} key={t.id}>
            <div>
              <strong>{t.label}</strong>
              <p>{t.revoked_at ? 'Отозван' : `До ${date(t.expires_at)}`}</p>
            </div>
            <button
              disabled={!!t.revoked_at || action.busy}
              onClick={() => {
                if (confirm('Отозвать CI токен?'))
                  void action.act(async () => {
                    await api(`/auth/ci-tokens/${t.id}`, 'DELETE');
                    setToken('');
                    refresh();
                  });
              }}
            >
              Отозвать
            </button>
          </div>
        ))}
      </Panel>
      <section className={`${styles.panel} ${styles.danger}`}>
        <h2>Архив и удаление</h2>
        <p>
          Архив сохраняет историю и запрещает новые прогоны. Удаление проекта необратимо и запрещено
          при активных прогонах.
        </p>
        <div className={styles.actions}>
          <button
            disabled={action.busy}
            onClick={() => {
              if (
                confirm(
                  project.data?.archived_at ? 'Вернуть проект из архива?' : 'Архивировать проект?',
                )
              )
                void action.act(async () => {
                  await api(`/projects/${id}`, 'PATCH', { archived: !project.data?.archived_at });
                  refresh();
                });
            }}
          >
            {project.data?.archived_at ? 'Вернуть из архива' : 'Архивировать'}
          </button>
          <button
            disabled={action.busy}
            onClick={() => {
              const name = prompt('Введите точное имя проекта для удаления');
              if (name !== null)
                void action.act(async () => {
                  await api(`/projects/${id}?confirm=${encodeURIComponent(name)}`, 'DELETE');
                  localStorage.removeItem('contractlab-draft-' + id);
                  refresh();
                  navigate('/projects');
                });
            }}
          >
            Удалить проект
          </button>
        </div>
      </section>
    </>
  );
}

const rootElement = document.getElementById('root');
if (rootElement)
  createRoot(rootElement).render(
    <StrictMode>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </StrictMode>,
  );
