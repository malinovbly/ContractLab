# ContractLab

Self-hosted web-инструмент проверки релизов API. Сравнивает OpenAPI-контракт, выполняет одинаковые GET-запросы на baseline/candidate и проверяет явно заданную матрицу доступа. Backend Python, отдельный durable worker и PostgreSQL; React UI; без Docker, внешнего AI и обязательных платных сервисов.

Статус: **проверенный Windows demo/test candidate, 78/88 задач**. Все22FR реализованы; regression 98backend/5component/3browser passed. Linux/production/hosted CI/A-06/native distribution gates открыты; полный проект не объявлен завершённым. Итог — FINAL_REPORT.md; сценарий защиты — DEMO.md; трассировка — docs/traceability.md. Последние результаты — TESTING.md, DEVELOPMENT_LOG.md и PROGRESS.md.

## Быстрый запуск в подготовленном проекте

По запросу владельца добавлен отдельный **Docker demo для самостоятельного запуска**: `docker compose up --build -d`, затем http://127.0.0.1:8000. Пароль/остановка/подробности — docs/docker-demo.md. Codex контейнеры не собирал и не запускал; ниже остаётся проверенный native путь.

```powershell
python tools/dev.py doctor
python tools/dev.py init --mode demo --installation contractlab-demo
python tools/dev.py frontend-build
python tools/dev.py up --installation contractlab-demo --hold
```

После readiness URL выводится в терминале. Login `operator`, пароль — private `.local/contractlab-demo/operator-password`. `init` сохраняет существующие ключи. Ctrl+C штатно останавливает свои процессы; альтернативно `python tools/dev.py down --installation contractlab-demo`. Все команды выполняет Codex в рамках разработки; инструкция сохранена для воспроизведения/защиты.

Новая копия требует уже имеющихся Python 3.14, Node 24/npm и согласованных PostgreSQL 17 binaries. Системные инструменты автоматически не скачиваются. Установка зависимостей только в проект:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r backend/requirements-dev.lock
npm.cmd --prefix frontend ci --ignore-scripts --cache .local/npm-cache
```

PostgreSQL текущего проекта находится в `.local/postgresql/pgsql/bin` (официальный ZIP разрешён владельцем и проверен по SHA-256). Для предоставленных binaries задаётся `CONTRACTLAB_PG_BIN`. Docker/Compose/контейнеры и глобальная установка пакетов не используются. Production profile намеренно закрыт до E13 security/OS gates.

## Основной путь

Создать demo-проект → «Контракты» (baseline / candidate-broken) → diff → «Прогоны» (Demo broken) → preflight → запуск → категории/детали/обе стороны → экспорт. Фикстуры и actors синтетические, показатели вычисляются по фактическим runs. Для fixed replay администратор выполняет `demo-reset --candidate fixed`, затем в отчёте выбирается candidate-fixed spec; manifest не генерируется заново. Старый отчёт неизменен.

Рабочие функции: projects/archive, immutable specs/environments/configurations, bounded JSON/YAML import, D01–D08, encrypted write-only credentials/revoke, GET generation/manual cases/fixtures/access/normalization/expiring exceptions, offline preflight, idempotent queued runs/cancel/lease/fencing/reconciliation, history, JSON/HTML export, replay и CI CLI. Credentials, response values и private manifest не экспортируются.

Scenarios UI включает формы выбора specs/environments/operations/actors и декларативный JSON editor для fixtures/manual assertions/rules. Значения credentials в него не помещаются. Только OAS 3.0.x и поддержанный поднабор: docs/supported-openapi.md. Single-operator установка не является multi-tenant SaaS.

## Проверки и API

`python tools/dev.py check` — format/lint/mypy/unit/tsc/ESLint/Vitest. `python tools/dev.py test-e2e` — отдельная test installation и реальный браузер. Полные integration/queue/restore commands — TESTING.md. Локальный Swagger UI: `/api/v1/docs`, только после входа оператора, все assets локальные; generated reference — docs/api.openapi.json, TS schemas — frontend/src/generated/api.ts, drift check `python tools/dev.py api-types --check`.

## Документация

REQUIREMENTS.md — требования и backlog; PLAN.md — задачи/зависимости; ARCHITECTURE.md и docs/adr — решения; SECURITY.md — trust boundaries/gates; TESTING.md — команды/evidence; docs/operations.md — startup/backup/restore/ограничения; THIRD_PARTY.md — license inventory; DEVELOPMENT_LOG.md — фактический вклад Codex; PROGRESS.md — checkpoint.

Код не публиковался. Окончательное публичное лицензирование собственного кода остаётся решением владельца (A-10). Наличие функционального demo не означает подтверждения спроса, неизвестной rubric курса, production безопасности или всей коммерческой готовности.
