# ContractLab — отчёт о реализации

4 декабря 2026, Asia/Yekaterinburg. **Подготовлен рабочий Windows demo/test candidate. Полный согласованный проект пока не завершён:** закрыто 78 из 88 задач PLAN, десять задач остаются открытыми или частичными. Это счёт задач, а не процент коммерческой готовности.

## Реализованный продукт

ContractLab проверяет изменение API на трёх уровнях: обещания OpenAPI, парные ответы baseline/candidate и явно заданные ожидания доступа. Все 22 функциональных требования имеют реализацию и автоматизированные проверки в локальном scope.

- Вход и выход оператора, сессия с CSRF/Origin, отзывные CI-токены с отдельной ролью.
- Создание, переименование, архивирование и подтверждаемое удаление проектов; неизменяемые ревизии спецификаций, сред и конфигураций.
- Импорт JSON/YAML OpenAPI 3.0.x с ограничениями, поддержанный поднабор, направленный diff D01–D08 и указатели причин.
- Зашифрованные write-only credentials по среде и actor, отзыв и проверка перед отправкой.
- Offline preflight, Schemathesis/Hypothesis, ручные GET-сценарии, logical fixtures и status/owner assertions.
- Durable очередь PostgreSQL, отдельный worker, история, прогресс, отмена, lease/heartbeat/fencing и reconciliation без скрытого retry.
- Валидация до нормализации, точные правила игнорирования и сортировки, ограниченные исключения со сроком действия.
- Redacted детали случаев и обеих сторон, JSON и автономный HTML, повтор сохранённого manifest с lineage, retention и GC.
- CLI run/wait/report/replay с кодами gate 0/1/2/3; полноценный адаптивный React UI, связанный с фактическим API.

Расширенные сценарии редактируются декларативным JSON с серверной валидацией. Продукт предназначен для одного доверенного оператора и синтетических тестовых данных; target runner исполняет только выбранные GET без тела. Multi-tenant SaaS и target mutations не входят в согласованный scope.

## Архитектура и стек

Модульный монолит: Python 3.14, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, psycopg и PostgreSQL 17.12. API и отдельный Python worker используют общую модель; PostgreSQL хранит durable queue и историю. Manifest шифруется и сохраняется до первого HTTP. Один активный run, два параллельных target-запроса, очередь до 20 заданий; leases и fencing защищают от stale completion.

Собственный HTTPX transport проверяет allowlist, DNS/IP/peer и TLS, закрепляет адрес соединения, запрещает redirects и ограничивает raw body/deadline. Генерация и импорт выполняются в bounded offline subprocess. React 19, TypeScript 5.9 и Vite 8 собираются в static UI того же origin. Точные версии и хеши зависимостей закреплены locks. Docker, внешние AI/LLM и платные API не требуются.

## Проверки и безопасность

`python tools/pipeline.py`: все 14 шагов завершились с exit 0. **98 backend-тестов и 5 Vitest прошли; исходный pipeline проверил 2 Playwright-сценария, расширенный набор из 3 сценариев прошёл из финального clean archive.** Покрытие строк backend — 87,86%, ветвей критических доменных правил — 87,67%; пороги 75/85 выполнены. Format, lint, mypy, tsc, ESLint, Prettier, build и проверка 29 generated API schemas прошли.

Реально проверены PostgreSQL loss/restart, конкурентная очередь, истечение lease/очереди, stale writes, остановка worker, отмена, отзыв credential, прямой независимый demo oracle, session/token expiry, коды CLI, TLS/SNI/DNS pinning, streaming caps и deadline. Encrypted backup восстановлен в отдельную DB; decrypt/report/HTTP smoke прошли. Browser проверяет broken→fixed→cancel→unavailable, повторный replay, reload/export, ошибки импорта/URL/JSON, запись и отзыв credential, архив. На проверенных overview/report views при 360/768/1440 axe не нашёл serious/critical нарушений. Это не полный pentest или сертификация WCAG.

После сверки AC-01 добавлен третий browser test: полное создание проекта, два valid imports, среды, сохранение конфигурации, preflight, запуск, детали и экспорт исключительно через UI, без готового demo seed. Отдельно прошёл за 8,0 с; runtime source не менялся. Весь расширенный набор из 3 сценариев прошёл за 33,4 с из финального clean archive. Evidence передачи фиксирует этот результат отдельно от предыдущего 14-шагового pipeline.

Python/npm audits: 0 известных уязвимостей в проверенных экосистемах после исправления cryptography 49→50.0.2. Проверка против фактических private secrets не обнаружила утечек. Сформированы Python/npm SBOM и notices: 99 Python distributions, 69 runtime; native inventory содержит хеши 156 файлов PostgreSQL. Source ZIP исключает PostgreSQL, browser, private installation и caches. Полный vendor-native CVE/redistribution review и лицензия собственного кода остаются открытыми.

Benchmark на доступном Windows host с 12 логическими CPU и более 20 GB доступной RAM: три прогона по 20 cases/40 requests, 5 clients, 100 synthetic history rows; 5,49–5,76 с, API p95 61,66 мс, peak RSS около 615 MiB. **A-06 с 4 vCPU/8 GB не подтверждён.** Compatible update/rollback сохранили historical report hash; локальный rollback занял 10,493 с, потеря прогонов — 0. Это не подтверждение production RPO/RTO.

## Запуск и материалы

В подготовленном каталоге ContractLab:

```powershell
python tools/dev.py doctor
python tools/dev.py init --mode demo --installation contractlab-demo
python tools/dev.py frontend-build
python tools/dev.py up --installation contractlab-demo --hold
```

URL выводится после readiness. Login `operator`, пароль находится в private installation file. Ctrl+C штатно завершает собственные процессы. Для новой копии нужны заранее доступные Python 3.14, Node 24/npm и согласованные PostgreSQL 17 binaries; зависимости устанавливаются только в проект по README/bootstrap. Финальная Windows clean-copy прошла все шесть команд за 210,58 с: новая source-копия, venv, npm и native DB офлайн, build/check и три browser tests. Это не пустая OS или Linux.

Проверенный ZIP: 1449944 байт, SHA-256 `21b9285837a26e961d3a50c6d3000c1534611047544cddff0eb98627f4b9c7b6`. Test revision — `b89eb43`; 141 исходный файл архива сопоставлен с commit `f62aace` с учётом CRLF/LF. Manifest честно отмечает dirty tree при упаковке: автоматически обновилась только сводка known-secret scan, затем сохранённая этим commit. Runtime trees совпадают с проверенным core `27ee0ba`. Полное подтверждение — source-verification.json; после clean-start архив не пересобирался.

README, PLAN, AGENTS, REQUIREMENTS, ARCHITECTURE, TESTING, SECURITY, THIRD_PARTY, CHANGELOG, ADR и DEVELOPMENT_LOG актуализированы. DEMO содержит десятиминутный сценарий и резервный показ. docs/operations описывает запуск, CLI, backup/restore/update и ограничения; docs/traceability связывает 51 требование и 8 AC с задачами, тестами, evidence и commits. PROGRESS хранит следующий шаг. Числа основаны на реальных artifacts в docs/evidence и work.

## Оставшиеся условия и готовность

Локальная синтетическая демонстрация подготовлена; автоматическая репетиция действий прошла. Устное выступление и неизвестная полная rubric преподавателя не проверены. Внешний production и полный выпуск пока не допускаются: Linux host отсутствует по ответу владельца; нет предоставленных production account/TLS/egress/minimal DB roles, внешнего backup host и hosted CI runner. Не завершены A-06 и native vendor review. Production mode намеренно отказывает в старте; demo DB использует отдельного cluster owner.

Известных блокирующих дефектов проверенного demo path нет. Открытые внешние gates сохранены в плане и не заменены успешными unit tests. Коммерческий потенциал — гипотеза для небольших API/QA-команд. Пилотов, подтверждённого спроса, выбранной лицензии собственного кода, проверки бренда и юридической готовности нет.

Вся наблюдаемая архитектура, дизайн, реализация, тесты, диагностика, исправления, документация и локальные commits выполнены Codex. Человек поставил задачу, разрешил project-local PostgreSQL ZIP и сообщил об отсутствии Linux host; ручного кода или тестов в доступной истории не наблюдалось. Недоступная история и экономия времени не выдумывались. Публикация, push и публичный release tag не выполнялись.
