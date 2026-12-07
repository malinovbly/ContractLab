# ContractLab

ContractLab проверяет совместимость двух версий API: контракт, ответы и права доступа.

- **Что показать на защите:** ошибочная версия → найденные дефекты → исправленная версия → успешный повтор проверки.
- **Стек:** Python / FastAPI, PostgreSQL, отдельный worker, React / TypeScript.
- **Данные демонстрации:** синтетические заказы и роли Alice, Bob, admin.

## 1. Запустить и войти

PowerShell, Docker Desktop в режиме **Linux containers**:

```powershell
cd C:\Users\Artemy\Documents\Codex\ContractLab
docker compose up --build -d
docker compose exec api python deploy/docker/runtime.py candidate broken
docker compose exec api cat /app/.local/contractlab-container/operator-password
```

- Открыть **http://127.0.0.1:8000**.
- Логин: **operator**.
- Пароль: вывод последней команды.
- `candidate broken` возвращает ошибочную версию API до начала проверки.

Codex проверил конфигурацию и инициализацию Docker, но не запускал контейнеры. Подробнее: [Docker demo](docs/docker-demo.md).

## 2. Найти ошибки в версии broken

1. Нажать **«Создать демо-проект»**.
2. Открыть **«Контракты»**, выбрать baseline и candidate-broken, нажать **«Сравнить контракты»**.
3. Открыть **«Прогоны»**, выбрать **Demo broken** → **«Проверить preflight»** → **«Запустить проверку»**.
4. Открыть отчёт. Ожидается **«Найдены изменения», 8/8 случаев выполнено**.
5. Выбрать категорию **«Доступ»** и открыть детали: Bob получил **200**, хотя ожидался **403**.
6. Скачать отчёт в **HTML** или **JSON**.

## 3. Исправить API и повторить тот же набор

**Выбор Demo fixed сам по себе не переключает сервер.** Сначала изменить режим тестового API:

```powershell
docker compose exec api python deploy/docker/runtime.py candidate fixed
```

1. Вернуться в отчёт broken-прогона.
2. В блоке повтора выбрать спецификацию **candidate-fixed** — ревизию с версией `2.0.1-fixed`.
3. Нажать **«Выполнить replay»**.
4. Ожидается **«Проверка пройдена», 8/8 случаев выполнено**.
5. Сравнить отчёты: прежний результат сохранён, набор запросов тот же, ссылка на исходный прогон видна в отчёте.

## Полезные команды

```powershell
# Состояние сервисов
docker compose ps

# Диагностика
docker compose logs --tail 100

# Остановка с сохранением данных и ключей в volumes
docker compose down
```

API-документация после входа: http://127.0.0.1:8000/api/v1/docs.

Без Docker: [требования и native-запуск](docs/operations.md#запуск-и-остановка).

## Проверки и готовность

- **Проверки 4 декабря:** 98 backend-тестов, 5 компонентных, 3 браузерных; чистый запуск Windows-копии пройден.
- **Дополнение 7 декабря:** 3 теста Docker-инициализации и статические проверки конфигурации пройдены.
- **Статус:** закрыто 78 из 88 задач; production-готовность не подтверждена — [PLAN.md](PLAN.md).
- **Границы:** один оператор, GET без тела, [поднабор OpenAPI 3.0.x](docs/supported-openapi.md). Платные API и внешний AI не требуются.

Проверки без Docker в подготовленном окружении:

```powershell
python tools/dev.py check
python tools/dev.py test-e2e
```

## Что открыть преподавателю

| Материал | Что в нём смотреть |
| --- | --- |
| [Docker demo](docs/docker-demo.md) | Запуск, переключение broken/fixed, остановка |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Компоненты, БД и жизненный цикл прогона |
| [TESTING.md](TESTING.md) | Тесты, команды и фактические результаты |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) | Работа Codex, ошибки, исправления и вмешательства человека |
| [Трассировка требований](docs/traceability.md) | Требование → задача → тест → evidence → commit |
| [FINAL_REPORT.md](FINAL_REPORT.md) | Реализованные функции, готовность и ограничения |
| [SECURITY.md](SECURITY.md), [THIRD_PARTY.md](THIRD_PARTY.md) | Защита данных, зависимости и лицензии |
