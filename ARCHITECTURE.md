# Архитектура ContractLab

Решения ADR-001–003 сохраняют PLAN 1.4/AUD-25–30. Описанный модульный монолит реализован; доказательства и границы проверки находятся в TESTING/docs/evidence. Production/Linux gates открыты.

Фактические уточнения: import выполняется в offline subprocess с 5s wall deadline/Windows Job Object; generation — отдельный bounded subprocess с UTF8 protocol. Ref expansion ограничен также 8MiB scalar budget. API-lifespan reconciler работает независимо от worker. Native server wrapper завершает owned процессы по private stop request, чтобы сохранить coverage. Per-project advisory lock сериализует config mutations и orphan GC. Partial findings сохраняются при прерывании. Runtime demo DB role — cluster owner; production profile fail-closed до минимальных OS/DB privileges и egress controls.

Модульный монолит: один Python-пакет, один дистрибутив API/worker/CLI с разными entrypoints. API управляет конфигурацией и заданиями, worker выполняет прогоны, PostgreSQL — источник состояния. В MVP результаты небольшие и хранятся в БД, HTML формируется по запросу; отдельный object storage и каталог для сырых ответов не нужны.

```mermaid
flowchart LR
  U[Браузер] --> P[FastAPI: static UI и API ingress]
  C[CLI в Python venv] --> P
  P --> A[FastAPI control API]
  A --> D[(PostgreSQL: конфигурация, runs, findings)]
  W[Python worker] --> D
  W --> T[Безопасный HTTPX transport]
  T --> B[Baseline API]
  T --> N[Candidate API]
  K[Secret files] --> A
  K --> W
```

Только worker обращается к целевым API. API не проверяет URL произвольным server-side fetch. Генератор получает уже проверенный schema document, не исполняет transport Schemathesis и не загружает `$ref` по сети. UI никогда не обращается к целевому API напрямую.

Модули: `identity`, `projects`, `contracts`, `configurations`, `runs`, `runner`, `reports`. Общие механизмы: `security`, `db`, `observability`. Route → application service → domain rule → repository/adapter; frontend не содержит бизнес-правил допуска к релизу.

## Сущности и инварианты

| Сущность | Основные данные и ограничения |
| --- | --- |
| Operator | Один активный оператор, login, Argon2id hash; bootstrap только из локальной административной команды |
| Session / ApiToken | Hash opaque token, role, expires_at/revoked_at; plaintext token выдаётся один раз |
| Project | UUID, name, archived_at; удаление запрещено при активном run |
| SpecRevision | project_id, original hash, canonical JSON, OAS version, validation/support report; immutable |
| EnvironmentRevision | project_id, label, base_url, target_policy_id, auth mode; immutable revision |
| CredentialRevision | project_id, environment_id, actor, ciphertext, key_id, revoked_at; immutable secret payload, write-only API; revoke — необратимая отметка, не удаление retained revision |
| ConfigurationRevision | project_id, refs на две specs/env/credential revisions, operations, fixtures, access matrix, normalization, budgets, исключения; immutable JSONB с schema_version |
| Run | project_id, config_revision_id, parent_run_id, seed, engine versions, status, gate, coverage, created/started/finished; бессрочный unique idempotency_key здесь не хранится |
| IdempotencyRecord | project_id+key unique, payload_digest, run UUID, expires_at; создаётся атомарно с run; живёт 24 ч по §5.6, без удаляющего cascade от Run |
| RunAttempt | run_id, attempt_no, worker_id, fencing token, lease_until, heartbeat, stop_reason; MVP не повторяет attempt автоматически |
| TestCase | run_id, stable_case_id, operation/mode/actor, encrypted canonical request+fixture mappings, digest; unique run_id+stable_case_id |
| Observation | case_id, side, attempt token, status, schema verdict, redacted bounded sample, latency, error; unique case_id+side |
| Finding | run_id, case_id nullable для contract diff, category, rule_id, severity, pointers, expected/observed, accepted_reason, fingerprint |
| AuditEvent | actor, action, project/run/config ID, time, outcome; без токенов и тел запросов |

`parent_run_id` — исторический UUID, не владеющий manifest ребёнка: в MVP это lineage metadata без self-FK, с проверкой принадлежности parent проекту при создании replay. После retention UI сообщает «исходный run удалён»; UUID и hash parent manifest остаются в snapshot. Replay копирует необходимые cases/mappings и имеет собственные references на retained revisions. Удаление parent не удаляет child, не меняет его отчёт и не делает его невоспроизводимым. Не сохранять весь parent бесконечно ради одного replay. GC учитывает ссылки всех retained runs/configurations; явный revoke credentials имеет приоритет над возможностью replay.

Credentials, specs и configurations, на которые ссылается retained run, не удаляются поодиночке. Rotation создаёт новую revision; прежние доступны только worker для replay до окончания retention или явного revoke. Отозванная credential запрещает replay и даёт preflight error. Использовать UTC timezone-aware timestamps, UUID, FK, ограничения статусов, индексы project+created_at и status+created_at, lease_until. При записи config проверять принадлежность всех ссылок одному project; FK по ID без этой проверки недостаточны.

```mermaid
erDiagram
  Project ||--o{ SpecRevision : содержит
  Project ||--o{ EnvironmentRevision : содержит
  Project ||--o{ CredentialRevision : содержит
  Project ||--o{ ConfigurationRevision : версионирует
  ConfigurationRevision }o--|| SpecRevision : выбирает_две
  ConfigurationRevision }o--|| EnvironmentRevision : выбирает_две
  ConfigurationRevision ||--o{ Run : запускает
  Run ||--o{ RunAttempt : исполняется
  Run ||--o{ TestCase : фиксирует
  TestCase ||--o{ Observation : две_стороны
  Run ||--o{ Finding : объясняет
  TestCase o|--o{ Finding : связан
  Project ||--o{ AuditEvent : аудит
```

Кратность «выбирает две» дополнительно обеспечивается полями baseline/candidate, not-null и проверкой проекта; ER не заменяет ограничения БД. Диаграммы контекста, компонентов/процессов, ER и последовательности перенести/актуализировать в `ARCHITECTURE.md`, хранить Mermaid-текст рядом с объяснением.

## Pipeline

1. **Preflight:** offline проверить revisions, синтаксис URL и admin policy, наличие настроек TLS/CA, fixtures, actors, secret refs/revoke, поддерживаемость GET без тела и бюджет. Никаких DNS/HTTP probes и проверки живого сертификата в preview: UI прямо показывает «связь с целью ещё не проверена». Реальные DNS/peer/TLS и доступность проверяет worker при исполнении в общем deadline. Другие target methods отклонить; не выводить права из `security` OpenAPI и не запускать пустой набор.
2. **Contract diff:** сопоставлять по HTTP method + normalized path, не по необязательному operationId. Для переименования path parameter без семантического изменения использовать каноническую форму пути и сигнал неоднозначности.
3. **Генерация:** через публичный API Schemathesis/Hypothesis в отдельном bounded subprocess, не выполняющем сетевых операций, получить cases по baseline, включая positives и явно невалидные inputs. Загружать только проверенный dictionary, не URL/file loaders; hooks из схем не регистрировать. Отсутствие сетевых вызовов проверяется T-GEN, а общий egress worker ограничен отдельно. Не использовать два независимых fuzz-прогона; не полагаться на нестабильный `.example()` как гарантию воспроизводимости. Сохранить deduplicated manifest до отправки, максимум 20 операций, 10 позитивных + 5 негативных случаев/операцию плюс до 20 ручных cases; общий cap 320 логических cases/640 запросов. Допускается меньше случаев с объяснением покрытия. Candidate-only операции показываются как additions в contract diff, но не генерируются по отсутствующей baseline-операции; их поведенческая проверка отложена и явно отражена в coverage.
4. **Execution:** один случай → baseline/candidate с одним логическим input. Сначала разрешить fixture mappings и credentials; не заменять произвольные IDs эвристически. Не повторять HTTP-запрос автоматически; негативные auth-тесты и 4xx — не transport error.
5. **Validation:** статус, content type, обязательность/тип и response schema каждой стороны по её собственной спецификации; отдельно проверить compatibility subset baseline в ответе candidate. Затем explicit assertions и дифференциальное сравнение. Raw-представление существует только в памяти с лимитом; доказательства редактируются до хранения.
6. **Comparison:** строгие JSON-типы (boolean не integer), missing отличается от null, object key order несущественен, array order существенен без явного sort-by-key; нет автоматического tolerance чисел. Diff выбранных значений по умолчанию активен; неизвестное изменение — finding для разбора, не доказанная ошибка бизнеса.
7. **Normalization:** точные JSON Pointer для игнорирования значений; нельзя игнорировать status/required existence/type. Сортировка массива только по уникальному ключу, дубликаты/отсутствие ключа — configuration error. Регулярные выражения и исполняемые пользовательские transforms отсутствуют.
8. **Finalization:** транзакционно сохранить observations/findings/coverage/gate для актуального fencing token. HTML строится из очищенной модели.

Стартовые лимиты: upload 2 МиБ; глубина JSON/YAML 40; expanded ref graph 5 000 nodes; parsed scalar 64 КиБ; aliases YAML запрещены; 30 с generation deadline; 5 с connect и 10 с общий request deadline; 1 МиБ response body (только identity encoding), bounded headers 16 КиБ; 32 КиБ очищенного sample в observation; 180 с run deadline; 2 concurrent requests; 5 req/s/origin. Достигнутый request/body/deadline cap — explicit error/incomplete, а не сравнение усечённых данных как полных. Устанавливать `Accept-Encoding: identity`, проверять response headers до чтения, читать raw stream без автоматического content decoding и считать фактические bytes, не доверяя Content-Length. Сжатое/неизвестное encoding отклоняется; TLS verify, Host/SNI и streaming проверяются ранним spike. Поддержка custom transports и raw streaming описана в [HTTPX transports](https://www.python-httpx.org/advanced/transports/) и [HTTPX streaming](https://www.python-httpx.org/quickstart/#streaming-responses); это подтверждает интерфейсы, но не корректность будущего адаптера. Poll UI — 2 с только для активного run; список результатов page size ≤100. Retention — 30 дней и максимум 100 терминальных runs/проект, с явным удалением старых и отображением политики; активные runs не удаляются.

#### Каталог контрактных правил

| ID | Изменение baseline → candidate | Решение в поддерживаемом поднаборе |
| --- | --- | --- |
| D01 | Удалены path/method или JSON response media type | Breaking для старого клиента |
| D02 | Добавлен обязательный input (parameter/body/property), optional input стал required | Breaking; удаление обязательности input само по себе совместимо |
| D03 | Удалён обязательный response property или он стал optional | Breaking; удаление optional property — warning с пояснением |
| D04 | Изменён тип input/output | Доказанное input narrowing или output widening — breaking; integer→number в input — расширение, а number→integer — сужение. Для output направления обратные; остальные изменения без доказательства включения — needs-review |
| D05 | Input enum сузился / output enum расширился | Breaking для прежнего множества допустимых inputs / известных клиенту outputs; обратные направления допустимы при прочих равных |
| D06 | Удалён ранее объявленный status / появился новый успешный status | Removed — breaking; новый успешный status — needs-review, не автоматически safe; обычное добавление 4xx — warning |
| D07 | Input bounds сужены / output bounds расширены; response nullable false→true | Breaking в поддерживаемых скалярных ограничениях; reverse — совместимо при прочих равных |
| D08 | Изменены security requirement, readOnly/writeOnly или additionalProperties | Needs-review, кроме доказуемого input narrowing/required output weakening; не объявлять универсальную совместимость |

Неизвестная конструкция получает `unsupported`, анализ сомнительной семантики — `needs_review`. Удаление обязательного поля в request и в response имеет разные последствия. `default` не равен точному ожидаемому коду; wildcard status codes не входят в исполняемый поднабор MVP. Минимизация counterexample/shrinking на живом API отложена: replay показывает сохранённый исходный случай без дополнительных запросов с побочными эффектами.

Позитивный сгенерированный input означает соответствие схеме, а не существование объекта или правильность бизнес-результата. Для каждой обязательной выбранной операции с object ID нужна fixture и хотя бы один известный успешный случай с заданным 2xx assertion; path IDs позитивных случаев берутся из fixture. В coverage отдельно считать schema-positive, negative и known-success assertions. Набор, состоящий только из 404 на случайных IDs, не выполняет обязательный known-success критерий и не даёт полный pass.

Классифицировать **финальные** inputs после fixture mapping, сериализации и подстановки auth refs отдельно для каждой стороны относительно baseline-контракта. Позитивный случай остаётся schema-valid на обеих сторонах; negative имеет хотя бы одно подтверждённое нарушение и одинаковую заявленную цель проверки. Записывать pointers/ограничения фактических нарушений; «ровно одно» гарантировать только для специально построенного corpus case, не для произвольного результата Schemathesis. Если mapping чинит invalid path ID либо меняет класс случая — исключить его до сети с явной причиной, ограниченной повторной генерацией и проверкой обязательного покрытия. Запрещённые Host/hop-by-hop/auth headers не fuzz-тестируются; negative auth задаётся отдельным явным сценарием. Не отправлять небезопасный запрос ради сохранения quota генерации.

Общий request deadline 10 с отсчитывается монотонными часами и охватывает DNS, connect, TLS, headers и всё чтение body; timeout ожидания отдельного chunk в HTTPX его не заменяет. Run deadline 180 с начинается при claim (`preparing`), включает генерацию, ожидание rate limit, HTTP и финализацию; ожидание queued ограничено отдельно. Ближайший deadline ограничивает каждую операцию, при отмене transport/subprocess закрываются. Slow-drip ответ с chunk чаще read timeout всё равно останавливается общим deadline. Это обязательная часть E02 spike и T-PAIR/T-CANCEL, не новая транспортная библиотека.

## Состояния и gate

```text
queued -> preparing -> running -> completed
   |          |           |
   +----------+-----------+--> cancelled
              +----------+--> failed / interrupted
```

`status` — жизненный цикл, `gate` — продуктовый итог. `completed` может иметь gate `regression`. `preparing` включает генерацию; обязательные generation skips не скрываются.

| Gate / CLI exit | Условие |
| --- | --- |
| pass / 0 | Для release-check есть выполненные обязательные случаи, обе стороны валидны, нет неподавленных blocking findings/ошибок/обязательных skips; для contract-only действуют отдельные условия ниже |
| regression / 1 | Проверка полная, найдены неподтверждённые breaking/needs-review, behavior differences или провалы explicit assertions |
| incomplete / 2 | Ошибка конфигурации/сети/auth ContractLab, baseline невалиден, unsupported обязательная операция, generation cap error, broken worker, timeout, нулевое покрытие |
| cancelled / 3 | Явная отмена; CI обязан трактовать как non-success |

Приоритет итогов: явная отмена → 3; иначе любая неполнота/ошибка baseline/runner → 2; иначе blocking candidate/contract finding → 1; иначе выполненное обязательное покрытие → 0. Findings сохраняются при любом gate. Baseline defect включает не только response schema, но и 5xx, нарушение обязательного known-success/access assertion и принятие заведомо invalid input. Если одинаковая ошибка доступа есть в обеих средах, сохранить обе находки и дать incomplete, а не pass за равенство ответов. Candidate-only schema/assertion defect при исправной baseline даёт regression, не infrastructure error. Разные допустимые 4xx на negative input могут быть informational difference; точный обязательный статус задаётся assertion. Истечение credentials цели — ошибка preflight/исполнения, если это не намеренный negative auth case.

Исключения фиксируются в snapshot на момент старта run; их expiry/revoke применяется к новому run и replay. Старый terminal report не пересчитывается от текущего времени, но UI может отдельно показать, что исключение теперь просрочено. Это не меняет исторический gate.

Два mode: `contract-only` и `release-check`. В MVP standalone contract-only — bounded синхронный анализ без сети, Run/Observation ORM и собственной истории: возвращает report DTO. E07 сохраняет static findings в составе release-check, а отдельный lifecycle contract-only не вводится. Для contract-only `pass` означает непустой выбранный scope, валидные входные схемы, полный static analysis в поддержанном поднаборе и отсутствие blocking static findings; `regression` — полный static analysis с blocking findings; `incomplete` — invalid/unsupported обязательная часть, превышение бюджета либо пустой scope. HTTP-счётчики имеют значение «не применимо», behavior/access — «не проверялись», отсутствие HTTP cases само по себе не incomplete этого mode. Нулевой release-check по-прежнему incomplete. Gate всегда возвращается вместе с mode/coverage; UI не помечает contract-only как полный допуск релиза. CLI `run/wait` для CI release gate принимает только release-check и завершает работу с кодом 2 при получении другого mode, даже если его static gate — pass.

### 5.6. Очередь, конкуренция и отмена

Получение queued через короткую транзакцию `FOR UPDATE SKIP LOCKED` и атомарное назначение attempt+lease. Такой приём применим к очередям; это не общий способ согласованного чтения: [PostgreSQL SELECT](https://www.postgresql.org/docs/17/sql-select.html). HTTP не выполняется под транзакционной блокировкой.

Heartbeat каждые 5 с, lease 30 с. Worker перед новым запросом проверяет cancel flag и lease; при потере БД прекращает новые запросы. Незавершённая attempt после истечения lease становится `interrupted`; job не перевыдаётся автоматически. Ручной replay создаёт новый run после проверки состояния fixtures. Любая запись observation/finding/progress/finalize требует действующего fencing token и нетерминального run; поздняя запись не может изменить уже завершённый отчёт. Это защищает состояние БД, но не отменяет уже отправленный запрос на target; UI и документация сообщают об этом. Отмена прекращает новые запросы, текущий может идти до 10 с; цель реакции ≤15 с. Не обещать exactly-once сетевые эффекты.

`POST /runs` с Idempotency-Key повторно возвращает тот же run для одинакового snapshot; при изменённом теле — 409. Ключ обязателен для submit/replay, ограничен по длине. Отдельная IdempotencyRecord хранит project+key (unique), digest канонического payload с разрешёнными revision IDs, run UUID и expires_at в течение 24 ч с первого принятого запроса; retries не продлевают срок. До expiry тот же key/payload не создаёт новый run даже при удалённом retention исходном run: вернуть 410 `idempotency_result_expired`, другой payload — 409. Ответ сообщает expiry; после 24 ч ключ может использоваться заново, CLI после истечения окна не делает автоматический resubmit и запрашивает статус по сохранённому run UUID. Sweep удаляет истёкшие records независимо от retention runs. При живом run обычный повтор возвращает прежний run. Возможность добавить несколько workers есть, но горизонтальное масштабирование включать только после T-QUEUE/T-STATE и измерений.

Лимит pending runs установки — 20 (`queued/preparing/running`); проверка и enqueue атомарны, при превышении 429 + Retry-After. Повтор с тем же Idempotency-Key возвращает прежний run до проверки квоты. Queued run, ожидающий более 10 минут, завершается incomplete с `queue_expired`; остановленный worker не оставляет бесконечный backlog. Проверить max/max+1 и concurrent enqueue в T-QUEUE. В MVP один worker; увеличение числа workers требует повторной проверки совокупных target budgets.

Reconciler истёкших lease/queue работает как лёгкая служебная coroutine в API lifespan, каждые 5 с при доступной БД, а не только внутри worker: смерть единственного worker не должна останавливать cleanup. Он выполняет короткие условные UPDATE, не исполняет target jobs и не заменяет durable queue. Несколько API-процессов безопасны за счёт compare-and-update; отдельный scheduler service не вводится. T-QUEUE должен убить единственный worker, оставить API/DB доступными и проверить переход в interrupted без повторного HTTP.

Replay никогда не генерирует inputs заново. Наследуются manifest, baseline, actors и fixture mappings; разрешено явно выбрать новую candidate spec/environment, новые credential refs тех же actors и revision comparison policies. Это производный run с перечислением отличий, не идентичный повтор конфигурации. Новые policies применяются только к observations; запрет менять path/query/body/method/actors/baseline/fixtures обязателен. Если нужно изменить эти inputs — обычный новый run. Действующая network policy и отзыв secrets проверяются даже для старого manifest; несовместимая конфигурация даёт preflight error. Сам target может измениться вне ContractLab, поэтому воспроизводимость требует отдельно подтверждённого состояния стенда.

## API и секреты

Префикс `/api/v1`; UUID IDs, UTC ISO-8601, серверная пагинация, JSON DTO. OpenAPI генерируется из backend, TS types — проектной командой с проверкой drift.

| Endpoint | Поведение |
| --- | --- |
| `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | Session, CSRF и rate limit; нет публичной регистрации |
| `POST /auth/ci-tokens`, `DELETE /auth/ci-tokens/{id}` | Только оператор, plaintext выдать один раз |
| `GET/POST /projects`, `PATCH/DELETE /projects/{id}` | Настройки, архивирование/контролируемое удаление |
| `POST /projects/{id}/specs`, `GET /projects/{id}/specs` | Multipart только для загрузки файла самой платформе; цель API multipart не поддерживается |
| `POST /projects/{id}/contract-diffs` | Выбор двух revision, bounded contract-only analysis |
| `POST /projects/{id}/environments`, `POST /projects/{id}/credentials` | Новые revisions; secrets write-only |
| `POST /projects/{id}/credentials/{revision_id}/revoke` | Только оператор; идемпотентная отметка revoked_at; payload revision не меняется; CI получает 403 |
| `POST /projects/{id}/configurations`, `POST /projects/{id}/preflight` | Fixture/matrix/rules/budget DTO, snapshot preview |
| `POST /projects/{id}/runs`, `GET /projects/{id}/runs` | 202 + Location/run_id; фильтр по status/gate |
| `GET /runs/{id}`, `GET /runs/{id}/cases`, `GET /runs/{id}/findings` | Snapshot, progress, coverage, pages |
| `POST /runs/{id}/cancel`, `POST /runs/{id}/replay` | Идемпотентная отмена; replay с явными revisions |
| `GET /runs/{id}/export?format=json` или `format=html` | Скачивание безопасного отчёта; без raw credentials |
| `/health/live`, `/health/ready` | Live без деталей; ready проверяет schema version/DB; наружу только минимальный ответ |

Ошибки: единая problem JSON модель `type,title,status,code,detail,instance,request_id,field_errors`; 400 — malformed, 401/403 — auth, 404 — отсутствующий объект, 409 — конфликт/immutable/active run, 413 — размер, 422 — валидное JSON с неверной конфигурацией, 429 — лимит, 503 — инфраструктура. Stack trace только в очищенном внутреннем логе. Target errors отражаются внутри run, а не как фиктивный 200-success бизнес-проверки.

### 5.8. Конфигурация и секреты

Pydantic Settings проверяет переменные на старте. `.env.example` содержит только безопасные placeholders, режим, лимиты и пути `*_FILE`. Production не запускается с dev credentials, debug, permissive origins или отсутствующим master key. Секреты поступают как локальные secret files с ограниченными ACL/read-only доступом runtime; `.env` не предназначен для plaintext токенов.

Credentials и request manifests шифруются Fernet с key_id; master key вне БД и release artifacts, резервируется отдельно. Fernet симметричен: любой процесс с ключом технически способен decrypt ([документация cryptography](https://cryptography.io/en/latest/fernet/)). API и worker входят в доверенную границу; API шифрует запись, не предоставляет decrypt/read-secret endpoints, обычное восстановление запроса выполняет worker. Это программное разграничение, а не криптографическая изоляция API от worker; KMS/новый сервис в MVP не добавлять. Пароли — Argon2id, sessions/API tokens — SHA-256 случайных 256-bit значений с constant-time проверкой. Компрометация любого процесса с ключом требует реагирования; нужны права файлов, сеть и ограниченный доступ. Публичный replay template содержит actor slots и placeholders; plaintext credentials в нём отсутствуют.

Неизменяемый логический manifest хранит метод/path/query, actor slot и fixture mappings, без credential plaintext и без привязки к новой credential revision при replay. Snapshot каждого run отдельно связывает slots с revision IDs; поэтому разрешённая замена credentials не изменяет inputs/digest manifest. Revoked status проверяется в preflight и перед каждой новой отправкой; отзыв во время run останавливает дальнейшие запросы этой revision с incomplete. Уже отправленный запрос отозвать средствами ContractLab нельзя. Revoke идемпотентен, доступен только оператору и аудируется без secret values; обновление сохранённого ciphertext при revoke запрещено.

```mermaid
sequenceDiagram
  participant UI as UI или CLI
  participant API as FastAPI
  participant DB as PostgreSQL
  participant W as Worker
  participant B as Baseline
  participant C as Candidate
  UI->>API: Создать run с Idempotency-Key
  API->>DB: Snapshot + queued
  API-->>UI: 202 run_id
  W->>DB: Claim lease и attempt token
  W->>DB: Сохранить encrypted manifest
  loop Один логический case
    W->>B: Запрос с baseline fixture и actor
    B-->>W: Ответ
    W->>C: Тот же case с candidate mapping
    C-->>W: Ответ
    W->>DB: Очищенные observations и findings
  end
  W->>DB: Атомарно finalize coverage и gate
  UI->>API: Получить run и отчёт
  API-->>UI: Результат без секретов
```

## ER

```mermaid
erDiagram
  Project ||--o{ SpecRevision : owns
  Project ||--o{ EnvironmentRevision : owns
  Project ||--o{ ConfigurationRevision : owns
  EnvironmentRevision ||--o{ CredentialRevision : rotates
  ConfigurationRevision ||--o{ Run : snapshots
  Run ||--o{ RunAttempt : fences
  Run ||--o{ TestCase : materializes
  TestCase ||--o{ Observation : compares
  Run ||--o{ Finding : reports
```
