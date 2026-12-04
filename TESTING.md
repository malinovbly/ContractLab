# Проверка ContractLab

Тестируемый стек: Python 3.14.0 / Windows 11 x64, PostgreSQL 17.12, React 19.3.1, TypeScript 5.9.3, Vite 8.4.1, Schemathesis 4.35.0 / Hypothesis 6.170.28. Точные деревья — requirements*.lock/package-lock.json, реестр — THIRD_PARTY.md. Linux wheels проверяются отдельно от Linux runtime.

## Команды

Из корня проекта, без Docker и глобальных установок:

```powershell
python tools/dev.py check
.\.venv\Scripts\python.exe -m pytest backend/tests -q --cov=contractlab --cov-config=backend/pyproject.toml --cov-report=json:work/coverage.json --junitxml=work/backend.xml
python tools/dev.py test-e2e
python tools/dev.py api-types --check
node tools/check-diagrams.mjs
.\.venv\Scripts\python.exe tools/benchmark.py
```

`check` проверяет format/lint/mypy/unit/tsc/ESLint/Vitest. Integration fixtures создают новый installation ID, отдельный PostgreSQL cluster/database, порты, ключи и четыре собственных Python-процесса. При завершении останавливаются только процессы с совпадающими PID/start time; общий host/dev/prod не используются. E2E допускает только APP_MODE=test. Snapshot/replay assertions выполняются на настоящих API/worker/БД, без mocks. Browser traces/video отключены, чтобы не сохранять passwords/HTTP login payload; скриншоты делаются после входа на синтетических данных.

Windows sandbox Codex изолирует процессы/loopback между отдельными вызовами shell. Поэтому весь stack и проверки живут в одном parent запуске; отдельная успешная команда pg_ctl не доказывает доступность БД следующему sandbox. В обычном терминале `up --hold` удерживает stack и завершает его по Ctrl+C.

## Трассировка

| Suite | Фактические тесты | Что проверяется |
| --- | --- | --- |
| T-IMPORT/T-SUBSET/T-DIFF | backend/tests/unit/test_openapi.py | JSON/YAML, duplicates, refs/cycles, 2 МиБ, D01–D08 и обратные совместимые изменения, demo oracle |
| T-NORM/T-ACCESS/T-COVERAGE | backend/tests/unit/test_comparison.py | Типы/missing/null, validate-before-normalize, сортировка, expiry, zero/incomplete gate |
| T-GEN/T-STATE | backend/tests/unit/test_generation.py | Изолированная генерация, одинаковый manifest, реальные negative violations после mapping |
| T-SSRF/T-PAIR | backend/tests/unit/test_transport.py | Реальный peer/Host/TLS, запрет redirects, все DNS answers, slow-drip deadline, body/header/encoding caps, URL обходы |
| T-LEAK | backend/tests/unit/test_evidence.py | Canary в неизвестных JSON keys/values не попадает в evidence |
| NFR-03 | backend/tests/unit/test_process_limits.py | Windows Job Object отклоняет 600 MiB allocation при cap 512 MiB |
| T-AUTH/T-PROJECT/T-DEMO/T-REPORT/T-EXPORT/T-REPLAY/T-CLI | backend/tests/integration/test_release.py | Реальные broken/fixed, immutable old report, same manifest, CLI process exits 1/0, CSRF/revoke/CI role/import/escaping |
| T-QUEUE/T-CANCEL | backend/tests/integration/test_queue.py | 24 конкурентных submit → 20 accepted/4 rate-limited; два claim; stale observation/finalize denied; kill only worker → API reconciles lease |
| T-RESTORE | backend/tests/integration/test_restore.py | pg_dump encrypted backup, отдельный cluster restore, decrypt, hash отчёта, HTTP smoke, отказ overwrite непустой БД |
| T-E2E/T-UIA11Y | frontend/e2e/release.spec.ts | Login, contract diff, preflight/run/reload, Bob finding, fixed replay, HTML, 1440/768/360 и axe |
| UI components/client | frontend/tests/report.test.tsx | Honest gate/coverage/mode, field errors, expired session, no automatic mutation retry |
| T-PERF | tools/benchmark.py | 20 cases/40 requests, 100 явно синтетических history fixtures, 5 clients, 3 одинаковых workload runs |

## Evidence и ограничения

Точные последние результаты и исправленные failures — DEVELOPMENT_LOG.md и docs/evidence. Большие JUnit/coverage/Playwright/audit artifacts находятся в gitignored work/. История не выдаёт предыдущий успешный прогон за проверку последующих изменений. Coverage subprocess собирается штатным завершением server wrapper/worker; аварийно убитый процесс может не выгрузить свои counters.

Измеренный benchmark: Windows 11, 12 логических CPU, более 20 GB available RAM в конце. Это фактический host, **не** подтверждение A-06 на 4 vCPU/8 GB. Повтор на ограниченном A-06 и native Linux остаются отдельными release gates. Hosted CI не запускался без предоставленного runner/access. Полный pentest и сертификация WCAG не заявляются.


## Проверенный checkpoint LOG-010 — 4 декабря 2026

`python tools/pipeline.py`:14steps exit0; backend **98passed**, Vitest5passed, Playwright2passed (retries0). Ruff/format/mypy34sources/tsc/ESLint/Prettier/build/API29schemas drift passed. Backend statement coverage **87.86%**, critical domain branch **87.67%**; пороги75/85 выполнены. Native real tests включают PostgreSQL loss/restart, queue expiry/24concurrent, stale writes, killed worker, encrypted restore, retention/revocation, CLI codes0/1/2/3, session/token expiry и direct demo oracle/reset.

Browser проверяет broken→fixed→cancel→unavailable/repeated replay/reload/export, negative import/target/JSON/credential revoke/archive. Axe serious/critical0 в проверенных overview/report views на1440/768/360; это не полная accessibility сертификация.

pip-audit OSV/npm audit0known vulnerabilities в проверенных package ecosystems; known-secret scan0violations. Генератор/parser isolated offline children; real TLS/SNI/DNS pin, raw caps/deadline проверены отдельными tests. Vendor native DLL vulnerability/legal redistribution review отдельно открыт.

Windows clean-start и3installation isolation пройдены; update/compatible rollback report hash сохранён,RTO10.493s/lost runs0. Исходные archive hashes/даты в evidence, новый final source archive получает отдельный manifest. Linux host отсутствует; hosted CI не запускался. Benchmark~5.5s/20cases,p95~61.66ms,RSS~615MiB на12CPU/>20GB, **A-06 не подтверждён**. Финальный исход: GO для локальной синтетической демонстрации; NO-GO для внешнего production/full release.


## Дополнение LOG-013

После сверки AC-01 добавлен configuration.spec.ts: valid import и создание конфигурации целиком через UI без seed/mocks. Финальный clean archive прошёл6commands exit0/210,58s, весь набор3browser tests passed33,4s,flaky0. Новый runtime код не добавлялся; full pipeline98backend/5Vitest и security findings остаются применимыми по tree-hash verification. Точная поставка и provenance — source-verification.json/browser-regression.json. Linux/production/A-06/native review/hosted CI gates не изменились.
