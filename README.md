# ContractLab

ContractLab проверяет совместимость двух версий API: контракт, ответы и права доступа.

- **Основной сценарий:** проверка версии → найденные изменения → исправление → повторная проверка.
- **Стек:** Python / FastAPI, PostgreSQL, отдельный worker, React / TypeScript.
- **Пример данных:** синтетические заказы и роли Alice, Bob, admin.

## 1. Запустить и войти

В корне проекта, PowerShell и Docker Desktop в режиме **Linux containers**:

```powershell
docker compose up --build -d
docker compose exec api python deploy/docker/runtime.py candidate broken
docker compose exec api cat /app/.local/contractlab-container/operator-password
```

- Открыть **http://127.0.0.1:8000**.
- Логин: **operator**.
- Пароль: вывод последней команды.
- `candidate broken` возвращает ошибочную версию API до начала проверки.

Подробности настройки и состояние проверок Docker-варианта: [запуск в Docker](docs/docker-demo.md).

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

## Тестирование

Проверки без Docker в подготовленном окружении:

```powershell
python tools/dev.py check
python tools/dev.py test-e2e
```

Набор проверок и результаты: [TESTING.md](TESTING.md).

## Ограничения

- Один оператор на установку.
- Запросы к тестируемому API: только GET без тела.
- OpenAPI 3.0.x в [поддержанном поднаборе](docs/supported-openapi.md).
- Текущая версия предназначена для локального использования; production-профиль отключён.
- Платные API и внешние AI-сервисы не требуются.

## Документация

| Материал | Что в нём смотреть |
| --- | --- |
| [Запуск в Docker](docs/docker-demo.md) | Настройка, переключение broken/fixed, остановка |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Компоненты, БД и жизненный цикл прогона |
| [TESTING.md](TESTING.md) | Тесты, команды и фактические результаты |
| [SECURITY.md](SECURITY.md) | Безопасность и работа с данными |
| [THIRD_PARTY.md](THIRD_PARTY.md) | Зависимости и лицензии |
