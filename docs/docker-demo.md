# Docker demo — запуск владельцем

7 декабря 2026. Подготовлено по прямому запросу «Предоставь команды запуска в докере я сам запущу». Codex не выполнял Docker/Compose commands, не собирал и не запускал контейнеры. Это дополнительная локальная demo-упаковка; она не закрывает Linux/production gates и не заменяет проверенный native запуск.

Нужен уже установленный Docker Desktop в режиме Linux containers, Compose v2 и доступ к Docker Hub/PyPI/npm для первой сборки. Установка Python/Node/PostgreSQL на Windows для этого пути не нужна. Сборка скачивает зависимости внутрь images, не копирует локальные .venv/node_modules/.local.

В PowerShell:

```powershell
cd C:\Users\Artemy\Documents\Codex\ContractLab
docker compose config --quiet
docker compose up --build -d
docker compose ps
docker compose exec api cat /app/.local/contractlab-container/operator-password
```

Открыть **http://127.0.0.1:8000**, login **operator**, password — вывод последней команды. Пароль создаётся случайно, сохраняется в private Docker volume, не находится в исходниках. Использовать именно 127.0.0.1: настройки Origin/CSRF согласованы с этим адресом. Публикуется только локальный порт8000.

В UI: «Создать демо-проект» → «Прогоны» → Demo broken → «Проверить preflight» → «Запустить проверку». После выполнения открыть находки и обе стороны. Для исправленной версии:

```powershell
docker compose exec api python deploy/docker/runtime.py candidate fixed
```

В отчёте выбрать candidate-fixed spec и нажать replay. Для следующей демонстрации аналогично задать `candidate broken`. Это переключает только локальные синтетические данные; сторонние API не изменяются.

Диагностика и остановка:

```powershell
docker compose logs --tail 100 initialize migrate api worker
docker compose logs --tail 100 db baseline candidate
docker compose down
```

`down` без дополнительных флагов сохраняет named volumes. Повторный `up` сохраняет ключи, пароль и историю. Существующая Windows installation .local/contractlab-demo не используется. Не удалять application_data или postgres_data для обычного перезапуска: оба тома вместе содержат историю и ключи её расшифровки. Остановка активного задания может оставить interrupted/incomplete при следующем запуске, автоматического retry нет.

## Устройство и пределы проверки

Compose запускает initialize → PostgreSQL health → migrate/bootstrap → API/два demo targets → worker. Миграционная ошибка блокирует API/worker. Все Python-компоненты работают uid/gid999; PostgreSQL из официального image переключается на своего postgres uid999. Demo DB user — cluster owner; это не production policy. API обслуживает built React, CDN и Node runtime не требуются.

API/worker/targets/migrate используют network namespace DB (`network_mode: service:db`): существующие 127.0.0.1 connections и точная demo allowlist сохраняются. Только API слушает0.0.0.0 внутри namespace; публикация хоста ограничена127.0.0.1:8000. DB5432 и targets8001/8002 на хост не публикуются. Решение — ADR-004.

Dockerfile использует официальные node24/Python3.14/PostgreSQL17 images, Debian bookworm; backend hash lock и npm package-lock сохраняются. Base tags не закреплены digest и их полное supply-chain/OS auditing не выполнялось; это не воспроизводимый коммерческий release. Собственная лицензия и прежние production gates остаются открытыми.

Проверено без container tools: Python initialization tests (idempotency/key preservation, incompatible/partial volume refusal), Ruff, YAML merge/dependency references/публикация порта/COPY paths. Загрузка официальной Compose JSON schema через shell не удалась из-за DNS sandbox; полный schema check и реальный build/runtime не объявляются пройденными. Первая команда выше выполняет фактическую проверку Compose на компьютере владельца. При ошибке нужны очищенные строки логов, без password/token output.

Справочные первоисточники: [Compose services](https://docs.docker.com/reference/compose-file/services/), [official Python image](https://github.com/docker-library/python/tree/master/3.14/slim-bookworm), [official PostgreSQL image](https://github.com/docker-library/postgres/tree/master/17/bookworm). Установка/запуск Docker в ходе работы Codex не выполнялись.
