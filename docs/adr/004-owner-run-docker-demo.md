# ADR-004: дополнительная Docker demo-упаковка для запуска владельцем

Дата:7декабря2026. Статус: файлы подготовлены, static checks пройдены, container build/runtime не проверены.

Контекст: владелец прямо запросил команды Docker и сообщил, что выполнит их самостоятельно. Ранее Codex реализовал и проверил Windows native путь; Docker Desktop недоступен агенту, а запрет на выполнение любых container-tool commands агентом сохраняется. Одних команд без Dockerfile/compose в репозитории было недостаточно для воспроизводимой инструкции.

Варианты: продолжить native demo; менять DB host/target URLs и transport для нескольких Docker DNS origins; либо сохранить текущие localhost connections в общем network namespace. Для запрошенной локальной demo выбран третий вариант. Он не меняет backend бизнес-логику, Settings production gate, pinned transport или target allowlist.

Решение: Dockerfile с Node builder/Python runtime и hash locks, официальный PostgreSQL17, отдельные init/migration/API/worker/target services. API/worker/targets/migrate присоединены к DB network namespace. Init сохраняет config/secrets в отдельном named volume, PostgreSQL имеет отдельный data volume; uid999 согласован с официальным postgres bookworm image. Init/migrate — барьеры до открытия API. Только API опубликован через127.0.0.1:8000; native установки не переносятся/не изменяются.

Последствия: это optional demo, не recommended production topology. Выход из DB network namespace потребует изменения подключения и отдельной transport/security проверки. Два named volumes нужно сохранять совместно. Первую build/runtime проверку выполняет владелец; Codex проверяет только разрешённые static/config tests и анализирует предоставленные ошибки. Floating base tags и отсутствие image audit сохраняются как ограничение, не закрывают NFR-10/E13 или прежние supply-chain gates.

Проверки: deploy/docker/runtime.py initialization tests и static compose/COPY review; фактический результат в DEVELOPMENT_LOG LOG-015 и docs/evidence/docker-static.json. Docker/Compose/version/build/config/run/pull команд Codex не выполнял.
