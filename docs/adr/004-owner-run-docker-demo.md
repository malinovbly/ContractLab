# ADR-004: дополнительная Docker demo-упаковка

Дата:7декабря2026. Статус: файлы подготовлены, static checks пройдены, container build/runtime не проверены.

Контекст: нужен отдельный способ локального запуска через Docker Desktop. Основной проверенный путь — Windows native. В автоматизированном окружении container tools недоступны и не выполняются; подготовка конфигурации и статические проверки отделены от сборки и запуска контейнеров. Для воспроизводимого запуска необходимы Dockerfile, Compose-конфигурация и инструкция.

Варианты: продолжить native demo; менять DB host/target URLs и transport для нескольких Docker DNS origins; либо сохранить текущие localhost connections в общем network namespace. Для локальной demo выбран третий вариант. Он не меняет backend бизнес-логику, Settings production gate, pinned transport или target allowlist.

Решение: Dockerfile с Node builder/Python runtime и hash locks, официальный PostgreSQL17, отдельные init/migration/API/worker/target services. API/worker/targets/migrate присоединены к DB network namespace. Init сохраняет config/secrets в отдельном named volume, PostgreSQL имеет отдельный data volume; uid999 согласован с официальным postgres bookworm image. Init/migrate — барьеры до открытия API. Только API опубликован через127.0.0.1:8000; native установки не переносятся/не изменяются.

Последствия: это optional demo, не recommended production topology. Выход из DB network namespace потребует изменения подключения и отдельной transport/security проверки. Два named volumes нужно сохранять совместно. Build/runtime проверяется отдельно в целевом окружении; автоматизированные проверки этого варианта пока ограничены static/config tests. Floating base tags и отсутствие image audit сохраняются как ограничение, не закрывают NFR-10/E13 или прежние supply-chain gates.

Проверки: deploy/docker/runtime.py initialization tests и static compose/COPY review; фактический результат в DEVELOPMENT_LOG LOG-015 и docs/evidence/docker-static.json. Docker/Compose/version/build/config/run/pull команд Codex не выполнял.
