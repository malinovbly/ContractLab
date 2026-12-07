# Native operations

Локальный demo/test работает без Docker, системной службы, нового runtime и изменения PATH. PostgreSQL ZIP 17.12-3 согласован владельцем; бинарники проекта не являются глобальной установкой. Внешний production запрещён до native Linux/TLS/egress/least-privilege gates E13. В частности, текущий отдельный demo cluster использует собственного cluster owner; это не production DB role design.

## Запуск и остановка

Требования: уже доступные Python 3.14, Node 24/npm и PostgreSQL 17 binaries. В текущем проекте PostgreSQL находится в `.local/postgresql/pgsql/bin`; другой путь задаётся через `CONTRACTLAB_PG_BIN`. Перед первым запуском `python tools/bootstrap.py` устанавливает зависимости только в проектные `.venv` и `frontend/node_modules`, сохраняя locks. Системные runtimes автоматически не устанавливаются.

```powershell
python tools/dev.py doctor
python tools/dev.py init --mode demo --installation contractlab-demo
python tools/dev.py frontend-build
python tools/dev.py up --installation contractlab-demo --hold
```

`init` не скачивает ПО, сохраняет прежние ключи/порты и закрывает каталог через ACL текущего пользователя. `up` создаёт только свою UUID database, выполняет singleton Alembic migration, bootstrap оператора, API/worker и две demo цели. Schema mismatch закрывает старт. `--hold` сохраняет процессы в текущем терминале; Ctrl+C вызывает штатное завершение. `down --installation ...` использует registry PID/start time и private installation ID stop file; через 15 с допускается принудительная остановка только оставшихся собственных процессов. PostgreSQL завершается fast shutdown.

URL печатается после readiness. Login `operator`, первоначальный пароль — закрытый `.local/<installation>/operator-password`, его не помещать в Git/скриншоты/логи. Master key, DB password и actor tokens находятся в том же private каталоге, отдельно от БД/static assets.

## Demo и CLI

`demo-seed` создаёт явно синтетический проект; UI кнопка доступна в demo mode. Фикстуры read-only; `demo-reset --candidate broken|fixed` меняет только локальный mode file, не выполняет target mutations. Для fixed replay нужно выбрать одновременно исправленную candidate spec. Внешние targets не включаются из UI: только administrator allowlist.

CLI: `python tools/dev.py cli --config <private-cli.json> run --project <uuid> --configuration <uuid>`, `wait <run>`, `replay <run> --candidate-spec <uuid>`, `report <run> --format html --output <path>`. Конфиг содержит server_url и token_file. CI token выдаётся один раз в UI и отзывается оператором. Run/wait/replay: pass=0, regression=1, incomplete/transport/auth=2, cancelled=3. Deadline не вызывает повторный submit. Report download возвращает 0 при успешном скачивании; для CI gate используйте wait.

## Backup и restore

Остановить intake и дождаться терминальных runs: backup отклоняет активные задания. Существующие archive/key files никогда не перезаписываются. В локальном профиле оба пути должны находиться под private проектным .local, в разных файлах/каталогах.

```powershell
python tools/dev.py backup --installation contractlab-demo --archive .local/contractlab-demo/backups/history.enc --key-file .local/contractlab-demo/recovery-keys/key.json
python tools/dev.py init --mode test --installation contractlab-test-restore
python tools/dev.py restore --installation contractlab-test-restore --archive .local/contractlab-demo/backups/history.enc --key-file .local/contractlab-demo/recovery-keys/key.json
python tools/dev.py up --installation contractlab-test-restore --hold
```

pg_dump custom archive шифруется Fernet, SHA-256 хранится в manifest; raw temp file удаляется в finally. Recovery key bundle содержит ключ шифрования и bootstrap/demo secrets, хранится отдельно от encrypted dump. Restore проверяет integrity/key installation ID и отказывает при любых существующих public tables. `pg_restore --exit-on-error --no-owner --no-acl` восстанавливает отдельную DB, исходная установка не меняется. Резервирование на **другой host/носитель** не проверено; две папки на том же диске не выполняют эту production цель.

Restore сохраняет старые snapshots/origins. На новой установке с другими портами старый target policy может не пройти preflight; создайте новые разрешённые environment/config revisions. Секреты/история читаются, исторические reports/gates не пересчитываются. Нет автоматического retry активных jobs после восстановления.

## Логи, update и ограничения

api.jsonl/worker.jsonl — JSON events с request_id/run_id/attempt_id, rotation 5 MiB × 3 файла на компонент. HTTPX/httpcore URL logging выключен. Отдельные stdout/stderr/postgres logs предназначены для локальной диагностики; внешнему production нужны supervisor/OS limits и проверенный общий log retention.

Update: stop intake → drain/cancel → encrypted backup + отдельно recovery keys → stop owned processes → установить проверенный source/frontend artifact и locked venv → singleton migrations → readiness/smoke. Не открывать traffic после ошибки миграции. Несовместимая DB migration откатывается восстановлением в отдельную установку, а не переустановкой Python-пакета.

`python tools/update_rehearsal.py` проверил два фактических локальных candidate archives на synthetic schema0001, отдельной installation и существующей locked venv: backup, failed migration/no API, update, compatible rollback, неизменный historical report hash. Update16.627s с искусственно заданной ошибочной revision; rollback RTO10.493s/lost runs0. SHA и scope — docs/evidence/update-rollback.json. Это compatible local rehearsal; несовместимой product migration пока нет. Отдельный restore test восстанавливает encrypted backup в пустую DB и проверяет decrypt/report/HTTP. Production lifecycle и external backup остаются открытыми.

Windows rehearsal не доказывает Linux NFR-10. Внешние HTTPS, firewall/egress, отдельный непривилегированный OS account, production DB roles, external backups и hosted CI ожидают предоставленную инфраструктуру/разрешения. Никаких системных правил/служб Codex не менял.
