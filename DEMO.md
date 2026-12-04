# Защита ContractLab

## Подготовка Codex

Рабочий каталог — ContractLab. Заранее доступны Python3.14, Node24/npm, Git, согласованные PostgreSQL17 binaries и существующий Chromium для QA. Продукту браузер QA не требуется. Все target данные синтетические. Интернет после подготовки locked dependencies для demo не требуется.

```powershell
python tools/dev.py doctor
python tools/dev.py init --mode demo --installation contractlab-demo
python tools/dev.py frontend-build
python tools/dev.py demo-reset --installation contractlab-demo --candidate broken
python tools/dev.py up --installation contractlab-demo --hold
```

`up` печатает фактический URL после readiness. Login operator, пароль в private installation file; не выводить его на проектор. Открыть приложение, войти, нажать «Создать демо-проект». Повторный seed создаёт новый синтетический проект; старые результаты сохраняются. На Windows terminal с `--hold` оставляется открытым. Остановка Ctrl+C или dispatcher down. Продукт не требует Docker, внешнего AI, платного API или публикации.

## Сценарий на 10 минут

| Время | Действие | Проверяемый результат |
| --- | --- | --- |
| 0:00–1:00 | Описать проблему: старый клиент после обновления API | Три уровня: обещания контракта, поведение, заданные ожидания доступа |
| 1:00–2:00 | Проект → Контракты, baseline/candidate-broken → сравнить | D02/D03/D04/D06 из независимого oracle; режим contract-only явно не проверяет поведение |
| 2:00–3:00 | Среды/actors и Сценарии | Две разрешённые цели, write-only credentials, logical fixture b-100/c-900, Bob expected403, игнорирование только id/time/request_id |
| 3:00–4:30 | Прогоны → Demo broken → preflight → запуск | Реальный queue/worker; 8 случаев, coverage и regression; reload сохраняет прогон |
| 4:30–5:30 | Категория access, case details | Candidate Bob200 при expected403; обе стороны redacted, required/type/status не скрываются normalization |
| 5:30–7:00 | Codex выполняет reset fixed; выбрать candidate-fixed, replay | Новый parent lineage, прежний manifest digest, 8/8 и pass; прежний broken report неизменен |
| 7:00–8:00 | Скачать JSON/HTML; CLI wait/report | Автономный HTML без внешних assets; gate CLI0/1/2/3 совпадает с API |
| 8:00–9:00 | ARCHITECTURE, tests/evidence, Git history | Python modular monolith/API+worker+PG, pinned transport, coverage/real E2E, исправления с regression tests |
| 9:00–10:00 | Честно показать ограничения и коммерческую гипотезу | GET/OAS3.0 subset, один оператор, Linux/production gates открыты; пилотов/подтверждённого спроса нет |

Fixed switch выполняется Codex в отдельном разрешённом терминале:

```powershell
python tools/dev.py demo-reset --installation contractlab-demo --candidate fixed
```

Для следующей демонстрации вернуть broken. Reset — локальный mode file; target mutation endpoints отсутствуют. Для показа generation выбрать GET /orders с query limit: generator version/seed/materialized cases доступны в отчёте. В основную короткую demo включены преимущественно явные cases для стабильного oracle.

## Тесты, резерв и объяснение архитектуры

`python tools/dev.py test-e2e` автоматически воспроизводит broken→fixed→cancel→unavailable на отдельной test installation, проверяет экспорт, 360/768/1440 и axe. Второй browser test проверяет ошибки импорта/URL/JSON, write-only credential/revoke и архив. Это репетиция действий, а не измерение устного выступления. `python tools/pipeline.py` запускает полный native workflow; его длительность не включается в десятиминутное выступление — показать завершённые artifacts и запустить подходящий короткий unit test.

Резерв: очищенные overview/broken/fixed screenshots, downloaded fixed-report.html и JSON summaries из последней test installation; source ZIP с checksum manifest. Не переносить config.json/password/master-key/DB dumps/traces. При недоступности demo явно назвать показ резервным artifact с датой и SHA, не выдавать его за live run. Подробные результаты в TESTING и docs/evidence, история в DEVELOPMENT_LOG.

Почему стек: Python соответствует курсу; FastAPI/Pydantic дают типизированный API; SQLAlchemy/Alembic — миграции; PG одновременно хранит историю и durable queue без отдельного брокера; отдельный worker изолирует lifecycle долгого задания; Schemathesis/Hypothesis генерируют bounded inputs offline, HTTPX transport контролируется приложением; React/TS обслуживается тем же origin. Все версии зафиксированы, изменения чужих схем не исполняют пользовательский код.

## Вклад Codex и человека

Codex создал app/backend/frontend/demo/миграции/CLI/tools/tests/документы, исследовал failures, обновил уязвимую зависимость, провёл реальные native/browser/restore/update проверки и создал локальные commits. Примеры самостоятельных исправлений: Windows UTF8 subprocess, Job Object venv child budget, stale replay key, UI route data race, сохранение findings после отказа БД. Связь причина→исправление→проверка сохранена в журнале.

В доступной истории человек поставил задачу, разрешил проектные PG ZIP binaries и сообщил об отсутствии Linux host. Ручной код/дизайн/запуск тестов пользователем не наблюдались. Нельзя вычислить экономию времени относительно несуществующей ручной команды или восстановить недоступные старые сессии. Полная rubric курса не предоставлена.

Коммерческая гипотеза: небольшие backend/QA команды, поддерживающие совместимость двух API releases. Возможная модель — локальная лицензия/сопровождение; цена/спрос/выручка не проверены. Перед коммерческим предложением нужны пилоты, выбор лицензии собственного кода, проверка названия и условий обработки данных, Linux/native production controls, внешние backups, эксплуатационный владелец. Multi-tenant/SaaS и target mutations в согласованный scope не входят.
