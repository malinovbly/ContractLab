# Безопасность ContractLab

Статус: threat model и обязательные меры; проверенные результаты добавляются только после выполнения. Внешний deployment запрещён до release gates.

Активы: credentials целей и оператора, схемы внутренних API, конфигурация сети, manifests, findings/exports, ключ шифрования и БД. Недоверенные входы: upload, URL/path/headers, schema examples, target response, значения форм, CI requests. Trust boundaries: browser→platform, API→DB, worker→target, процесс→OS/файлы/сеть, export→чужой browser. Оператор доверенный, но ошибочная конфигурация и компрометация его сессии учитываются.

ContractLab выполняет активные запросы к другим системам: прежде всего это потенциальный SSRF proxy и источник повреждения тестовых данных. Сканер OWASP не заменяет контроль этих границ. Продукт проверяет **заданные** access cases, а не доказывает отсутствие всех BOLA/IDOR и иных уязвимостей.

### 10.2. Проверка категорий OWASP

Ориентиры: [OWASP Top 10:2025](https://top10.owasp.org/2025/) и [OWASP API Security](https://owasp.org/www-project-api-security/). Нумерацию и применимость пересмотреть перед release, не копировать устаревший checklist как сертификат.

| Категория Top 10:2025 | Проверка ContractLab |
| --- | --- |
| A01 Broken Access Control | Protected endpoints, CI role, project references, denied secret reads; T-AUTH/T-PROJECT |
| A02 Security Misconfiguration | Production defaults, CORS/debug/docs, listening addresses/ports, resource limits; T-DEPLOY |
| A03 Software Supply Chain Failures | Locks, hashes, SBOM, artifact/dependency audit; T-SUPPLY |
| A04 Cryptographic Failures | TLS verify, Argon2id, encryption key separation, restore; T-LEAK/T-RESTORE |
| A05 Injection | Parameterized SQL, no eval/shell scripts, HTML escaping; T-WEBSEC |
| A06 Insecure Design | Explicit budgets, GET-only targets, immutable snapshots, bounded runners; T-STATE/T-COVERAGE |
| A07 Authentication Failures | Session expiry/revoke, CSRF, brute-force limits; T-AUTH |
| A08 Software or Data Integrity Failures | Pinned artifacts, schema validation, immutable manifest, migration integrity; T-REPLAY |
| A09 Security Logging and Alerting Failures | Audit outcomes без secrets, heartbeat failure and operator signal; T-QUEUE/T-LEAK |
| A10 Mishandling of Exceptional Conditions | Fail closed при timeout, truncation, lease loss и partial run; T-CANCEL/T-REPORT |

Для API отдельно проверить object/function/property-level authorization, mass assignment, authentication, resource consumption, SSRF, inventory и unsafe consumption of target API. Бизнес-route DTO использует allowlist полей, а не присваивание модели из произвольного JSON. Фактические результаты записываются по каждому пункту «проверено / не применимо с причиной / не проверено».

### 10.3. Обязательные меры

**Исходящая сеть (SEC-02).** Администратор задаёт точные scheme+host+port+path-prefix и ожидаемые IP/CIDR. Оператор не расширяет policy из UI. По умолчанию private/loopback/external targets запрещены. Исключение только APP_MODE=demo/test: явные origins 127.0.0.1 с выделенными портами двух собственных demo процессов, проверенными installation config/registry; не вся loopback сеть и не произвольный порт. ::1 не разрешается автоматически. Backend ingress, DB, Vite/debug, metadata, link-local/multicast/host gateway всегда запрещены. Production не принимает demo loopback exception. IPv4/IPv6/mapped/decimal/hex/DNS variants и port collisions покрываются T-SSRF/T-CLEAN. Подмена demo процесса другим сервисом на том же порту — риск общего host; проверять process ownership/readiness, не обещать криптографическую peer identity по одному PID.

Разрешены только http/https без userinfo/fragment, произвольных schemes/proxy env. Join path не допускает смену origin через `//`, absolute URLs, encoded separators и обход prefix; повторная проверка конечного URL обязательна. DNS проверяется перед соединением, все полученные адреса проверяются; custom HTTPX/httpcore transport соединяется с проверенным pinned IP, сохраняя Host и TLS SNI/certificate verification. DNS rebind не должен менять фактического peer после проверки. Redirects отключены; `trust_env=False`, cookies не переносятся, response links не исполняются. Перед каждым run политика проверяется по текущему admin-файлу, не только старому snapshot. Технические рекомендации: [OWASP SSRF Prevention](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).

Раздельные native процессы/venv не являются egress firewall или полноценной OS sandbox. При локальной demo допустим только доверенный оператор и синтетические данные с точечным transport allowlist; запускаемый от того же OS account worker технически разделяет права файлов/сети. Для внешнего production нужны проверенные отдельный непривилегированный account, ACL и host firewall/egress rules с реальными negative reachability tests; Codex не меняет системную конфигурацию без разрешения. До доказательства controls/SSRF внешнее размещение и произвольные targets не допускаются. Добавлять container runtime ради этой проверки запрещено.

**Секреты/данные (SEC-03).** Secrets write-only; env/actor credentials отдельно на обе среды; известные secret header/query names маскируются без учёта регистра. По умолчанию не хранить raw response body/header и arbitrary values. Безопасное доказательство — pointer, тип, категория и bounded sample только разрешённых синтетических полей; неизвестные значения скрыты. В UI маркировать redaction, не притворяться полным replay из redacted sample. Нормализация отвечает за семантику сравнения, redaction — за раскрытие данных; первое не должно скрывать провал, второе выполняется до логирования/persistence/export.

Spec upload тоже способен содержать secrets в examples/descriptions. MVP предназначен для синтетических schemas/fixtures; при импорте предупреждать и проверять известные credentials/canaries. Если найдены — отклонить import до persistence с указателем, но без повторения секретного значения. Сохранять можно только прошедшую такую проверку schema; разветвление «возможно, encrypted spec» в MVP не вводится. Универсальное автоматическое распознавание PII не гарантируется; synthetic-data ограничение отражается в SECURITY и UI. Нельзя заявлять, что regex-redactor делает любые реальные данные безопасными.

Manifest содержит только необходимые inputs и secret refs; encrypted at rest, plaintext не экспортируется. Логи — route template/ID, outcome, timings, без полного URL query/token/body. Не копировать реальные credentials в промпты, Git, screenshots или DEVELOPMENT_LOG. Backups шифруются, доступ к ним ограничен; ключ отдельно. Сроки хранения охватывают БД, exports и CI artifacts; скачанные отчёты удаляются владельцем отдельно.

**Web/auth (SEC-01/05).** Session cookie HttpOnly, SameSite=Lax/Strict, Secure в HTTPS production, rotation при login, TTL 8 ч, logout server-side revoke. CSRF token и Origin checking для state-changing cookie requests; CI Bearer auth не смешивается с cookie fallback. CI token случайный, bounded expiry (по умолчанию 30 дней) и отзывной, роль ограничена. Login rate limit: 5 неудачных попыток/мин по IP+login, generic error; персистентный простой limiter в БД, без обязательного кеша. HTTPS для внешней установки, allowlist origins/same-origin UI, CSP, no-sniff, frame-ancestors, безопасные download headers. Интерактивные API docs доступны только аутентифицированному оператору либо отключены в production; assets локальные.

**Недоверенные данные (SEC-04).** Pydantic bounds, supported OAS validator, safe YAML с запретом tags/aliases/duplicate keys, graph/time caps, никаких remote refs/URL import. Генератор изолирован по CPU/memory/time и не исполняет hooks из файла пользователя. HTTP headers запрещают Host/Connection/Content-Length/Transfer-Encoding override и CRLF; request body/URL не попадают в shell. User-provided code/templates/plugins отсутствуют. Ограничения §5.4 enforced backend, UI только помогает.

**Зависимости/поставка (SEC-06).** pip-audit/npm audit, project-local SBOM/secret scanner (либо проверенный доступный аналог) выбираются по версиям/лицензиям в E02. Lock/hashes/provenance, bundled OpenSSL/libpq/browser/native assets и notices обязательны; OS inventory только для реально поставляемой среды. Не выполнять image scans через Docker. Runtime не работает с admin/root правами, каталоги данных/ключей закрыты ACL, resource/time/process limits доказаны на Windows/Linux. Не устанавливать scanner/SDK/system libs без разрешения и не считать отсутствие инструмента успешным audit. Необязательная контейнерная упаковка остаётся отдельно непроверенной Codex и не включается в подтверждённый release.

### 10.4. Security release gate и реагирование

Проходит T-AUTH/T-SSRF/T-LEAK/T-WEBSEC/T-SUPPLY; нет default production password, secret в Git или открытой DB. High/critical применимые findings исправлены; ложные positives имеют evidence. Отказной тест проверяет, что небезопасная конфигурация не стартует. Результаты scanner не равны юридическому заключению или полному pentest.

При обнаружении утечки: остановить runner/intake, отозвать credentials и sessions, не разносить secret по новым логам, исправить redaction и добавить canary regression, определить затронутые exports/backups/artifacts, подготовить перечень действий владельцу. Публичное уведомление и контакт с третьими лицами выполняются только с разрешения владельца. SECURITY содержит способ приватно сообщить о проблеме после появления реального контактного адреса; вымышленный адрес не указывать.


## Фактический security checkpoint LOG-010 — 4 декабря 2026

`python tools/pipeline.py`:14steps exit0; backend **98passed**, Vitest5passed, Playwright2passed (retries0). Ruff/format/mypy34sources/tsc/ESLint/Prettier/build/API29schemas drift passed. Backend statement coverage **87.86%**, critical domain branch **87.67%**; пороги75/85 выполнены. Native real tests включают PostgreSQL loss/restart, queue expiry/24concurrent, stale writes, killed worker, encrypted restore, retention/revocation, CLI codes0/1/2/3, session/token expiry и direct demo oracle/reset.

Browser проверяет broken→fixed→cancel→unavailable/repeated replay/reload/export, negative import/target/JSON/credential revoke/archive. Axe serious/critical0 в проверенных overview/report views на1440/768/360; это не полная accessibility сертификация.

pip-audit OSV/npm audit0known vulnerabilities в проверенных package ecosystems; known-secret scan0violations. Генератор/parser isolated offline children; real TLS/SNI/DNS pin, raw caps/deadline проверены отдельными tests. Vendor native DLL vulnerability/legal redistribution review отдельно открыт.

Windows clean-start и3installation isolation пройдены; update/compatible rollback report hash сохранён,RTO10.493s/lost runs0. Исходные archive hashes/даты в evidence, новый final source archive получает отдельный manifest. Linux host отсутствует; hosted CI не запускался. Benchmark~5.5s/20cases,p95~61.66ms,RSS~615MiB на12CPU/>20GB, **A-06 не подтверждён**. Финальный исход: GO для локальной синтетической демонстрации; NO-GO для внешнего production/full release.

Открытые риски: native vendor CVE/лицензии — до поставки binary bundle; Linux/least-privilege/TLS/egress — до внешнего размещения; external backup/RPO — до реальных данных; owner own-code license и private reporting contact — до публикации. Сроки выражены deployment gates, календарные обещания не выдумываются. Ответственный за проверку при предоставленном доступе — Codex; решение о ресурсах/лицензии — владелец. Сейчас production settings отказывают в старте.


## Дополнение LOG-013

После сверки AC-01 добавлен configuration.spec.ts: valid import и создание конфигурации целиком через UI без seed/mocks. Финальный clean archive прошёл6commands exit0/210,58s, весь набор3browser tests passed33,4s,flaky0. Новый runtime код не добавлялся; full pipeline98backend/5Vitest и security findings остаются применимыми по tree-hash verification. Точная поставка и provenance — source-verification.json/browser-regression.json. Linux/production/A-06/native review/hosted CI gates не изменились.
