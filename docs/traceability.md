# Трассировка реализации

Дата4декабря2026. Последний полный native pipeline: 98 backend tests passed, 5 Vitest, 3 Playwright. Evidence pipeline.json и work/backend.xml/coverage.xml/playwright-results.json. Команда python tools/pipeline.py; exit0. Ниже passed означает проверенный Windows demo/test scope. Partial сохраняет внешний gate, не означает успешное завершение всего требования.

| Requirement/AC | Задачи | Test/evidence | Исход | Commit |
| --- | --- | --- | --- | --- |
| FR-01 | E04 | test_release auth/project/SSRF, test_cli expiry, browser negative | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-02 | E04 | test_release auth/project/SSRF, test_cli expiry, browser negative | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-03 | E05 | test_openapi/importer, test_release upload/export, E2E contract-only | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-04 | E05 | test_openapi/importer, test_release upload/export, E2E contract-only | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-05 | E05 | test_openapi/importer, test_release upload/export, E2E contract-only | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-06 | E04 | test_release auth/project/SSRF, test_cli expiry, browser negative | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-07 | E04 | test_release auth/project/SSRF, test_cli expiry, browser negative | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-08 | E06 | test_configuration/generation, release/preflight/manifest/replay | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-09 | E06 | test_configuration/generation, release/preflight/manifest/replay | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-10 | E07 | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-11 | E08 | test_comparison: raw validation/normalization/exception/access + real broken/fixed | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-12 | E08 | test_comparison: raw validation/normalization/exception/access + real broken/fixed | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-13 | E07 | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-14 | E07 | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-15 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-16 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-17 | E10 | test_cli + release CLI0/1, local14step pipeline; hosted not run | passed: local scope | c5d3e0f/27ee0ba |
| FR-18 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-19 | E08 | test_comparison: raw validation/normalization/exception/access + real broken/fixed | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-20 | E03 | tests/integration/test_demo.py + test_openapi static oracle | passed: local scope | c5d3e0f/27ee0ba |
| FR-21 | E06 | test_configuration/generation, release/preflight/manifest/replay | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| FR-22 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| NFR-01 | E14 | clean_start, browser rehearsal, structural docs check; final doc commit pending | passed: local scope | 27ee0ba; doc commit pending |
| NFR-02 | E12 | pipeline/audits/secret scan/real fault tests; scope limits explicit | partial: внешние gates PLAN checkpoint | c5d3e0f/27ee0ba |
| NFR-03 | E07 | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| NFR-04 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| NFR-05 | E07 | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| NFR-06 | E11 | npm check/build,5Vitest,2real Playwright,3widths/axe | passed: local scope | 30605f0/27ee0ba |
| NFR-07 | E11 | npm check/build,5Vitest,2real Playwright,3widths/axe | passed: local scope | 30605f0/27ee0ba |
| NFR-08 | E02 | pipeline0–5, unit transport/TLS/generation, clean-start/isolation/native inventory | passed: local scope | c5d3e0f/27ee0ba |
| NFR-09 | E12 | pipeline/audits/secret scan/real fault tests; scope limits explicit | passed: local scope | c5d3e0f/27ee0ba |
| NFR-10 | E13 | restore/update-rollback evidence, external deploy not performed | NOT VERIFIED: Linux host отсутствует | c5d3e0f/27ee0ba |
| NFR-11 | E13 | restore/update-rollback evidence, external deploy not performed | partial: внешние gates PLAN checkpoint | c5d3e0f/27ee0ba |
| NFR-12 | E12 | pipeline/audits/secret scan/real fault tests; scope limits explicit | partial: внешние gates PLAN checkpoint | c5d3e0f/27ee0ba |
| RULE-01 | E05 | test_openapi/importer, test_release upload/export, E2E contract-only | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| RULE-02 | E06 | test_configuration/generation, release/preflight/manifest/replay | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| RULE-03 | E08 | test_comparison: raw validation/normalization/exception/access + real broken/fixed | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| RULE-04 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| RULE-05 | E08 | test_comparison: raw validation/normalization/exception/access + real broken/fixed | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| RULE-06 | E07 | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| SEC-01 | E04 | test_release auth/project/SSRF, test_cli expiry, browser negative | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| SEC-02 | E04 | test_release auth/project/SSRF, test_cli expiry, browser negative | partial: внешние gates PLAN checkpoint | c5d3e0f/30605f0/27ee0ba |
| SEC-03 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| SEC-04 | E05 | test_openapi/importer, test_release upload/export, E2E contract-only | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| SEC-05 | E04 | test_release auth/project/SSRF, test_cli expiry, browser negative | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| SEC-06 | E12 | pipeline/audits/secret scan/real fault tests; scope limits explicit | partial: внешние gates PLAN checkpoint | c5d3e0f/27ee0ba |
| BR-01 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| BR-02 | E14 | clean_start, browser rehearsal, structural docs check; final doc commit pending | passed: local scope | 27ee0ba; doc commit pending |
| BR-03 | E14 | clean_start, browser rehearsal, structural docs check; final doc commit pending | partial: внешние gates PLAN checkpoint | 27ee0ba; doc commit pending |
| BR-04 | E11 | npm check/build,5Vitest,2real Playwright,3widths/axe | partial: внешние gates PLAN checkpoint | 30605f0/27ee0ba |
| BR-05 | E12 | pipeline/audits/secret scan/real fault tests; scope limits explicit | partial: внешние gates PLAN checkpoint | c5d3e0f/27ee0ba |
| AC-01 | E11 | npm check/build,5Vitest,2real Playwright,3widths/axe | passed: local scope | 30605f0/27ee0ba |
| AC-02 | E05 | test_openapi/importer, test_release upload/export, E2E contract-only | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| AC-03 | E08 | test_comparison: raw validation/normalization/exception/access + real broken/fixed | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| AC-04 | E08 | test_comparison: raw validation/normalization/exception/access + real broken/fixed | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| AC-05 | E07 | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| AC-06 | E09 | test_release/report schema/exports/replay + test_retention3 + E2E | passed: local scope | c5d3e0f/30605f0/27ee0ba |
| AC-07 | E14 | clean_start, browser rehearsal, structural docs check; final doc commit pending | passed: local scope | 27ee0ba; doc commit pending |
| AC-08 | E14 | clean_start, browser rehearsal, structural docs check; final doc commit pending | partial: внешние gates PLAN checkpoint | 27ee0ba; doc commit pending |

## Карточки закрытых задач

Каждая строка связывает точный task ID с фактическими файлами и проверкой. Изменения core/UI проверены pipeline; документы проверены структурно, не выдаются за app tests. История исходных failures и альтернатив — LOG-006–010. Общий DoD этапа с открытой задачей не считается пройденным.

| Task | Файлы/результат | Проверка/evidence | Commit |
| --- | --- | --- | --- |
| E00-T01 | REQUIREMENTS/README/AGENTS/.gitignore | structural review, Git baseline | 8cece70/6acffb6 |
| E00-T02 | REQUIREMENTS/README/AGENTS/.gitignore | structural review, Git baseline | 8cece70/6acffb6 |
| E00-T03 | REQUIREMENTS/README/AGENTS/.gitignore | structural review, Git baseline | 8cece70/6acffb6 |
| E00-T04 | REQUIREMENTS/README/AGENTS/.gitignore | structural review, Git baseline | 8cece70/6acffb6 |
| E00-T05 | REQUIREMENTS/README/AGENTS/.gitignore | structural review, Git baseline | 8cece70/6acffb6 |
| E01-T01 | ARCHITECTURE/SECURITY/docs/adr/report.schema/wireframes | tools/check-diagrams.mjs, report JSON schema integration | 6acffb6/27ee0ba |
| E01-T02 | ARCHITECTURE/SECURITY/docs/adr/report.schema/wireframes | tools/check-diagrams.mjs, report JSON schema integration | 6acffb6/27ee0ba |
| E01-T03 | ARCHITECTURE/SECURITY/docs/adr/report.schema/wireframes | tools/check-diagrams.mjs, report JSON schema integration | 6acffb6/27ee0ba |
| E01-T04 | ARCHITECTURE/SECURITY/docs/adr/report.schema/wireframes | tools/check-diagrams.mjs, report JSON schema integration | 6acffb6/27ee0ba |
| E01-T05 | ARCHITECTURE/SECURITY/docs/adr/report.schema/wireframes | tools/check-diagrams.mjs, report JSON schema integration | 6acffb6/27ee0ba |
| E01-T06 | ARCHITECTURE/SECURITY/docs/adr/report.schema/wireframes | tools/check-diagrams.mjs, report JSON schema integration | 6acffb6/27ee0ba |
| E02-T01 | tools/dev/bootstrap, locks, migrations, transport/importer | pipeline0–5, unit transport/TLS/generation, clean-start/isolation/native inventory | c5d3e0f/27ee0ba |
| E02-T02 | tools/dev/bootstrap, locks, migrations, transport/importer | pipeline0–5, unit transport/TLS/generation, clean-start/isolation/native inventory | c5d3e0f/27ee0ba |
| E02-T03 | tools/dev/bootstrap, locks, migrations, transport/importer | pipeline0–5, unit transport/TLS/generation, clean-start/isolation/native inventory | c5d3e0f/27ee0ba |
| E02-T04 | tools/dev/bootstrap, locks, migrations, transport/importer | pipeline0–5, unit transport/TLS/generation, clean-start/isolation/native inventory | c5d3e0f/27ee0ba |
| E02-T05 | tools/dev/bootstrap, locks, migrations, transport/importer | pipeline0–5, unit transport/TLS/generation, clean-start/isolation/native inventory | c5d3e0f/27ee0ba |
| E02-T06 | tools/dev/bootstrap, locks, migrations, transport/importer | pipeline0–5, unit transport/TLS/generation, clean-start/isolation/native inventory | c5d3e0f/27ee0ba |
| E02-T07 | tools/dev/bootstrap, locks, migrations, transport/importer | pipeline0–5, unit transport/TLS/generation, clean-start/isolation/native inventory | c5d3e0f/27ee0ba |
| E03-T01 | demo/api/specs/fixtures/expected-findings | tests/integration/test_demo.py + test_openapi static oracle | c5d3e0f/27ee0ba |
| E03-T02 | demo/api/specs/fixtures/expected-findings | tests/integration/test_demo.py + test_openapi static oracle | c5d3e0f/27ee0ba |
| E03-T03 | demo/api/specs/fixtures/expected-findings | tests/integration/test_demo.py + test_openapi static oracle | c5d3e0f/27ee0ba |
| E03-T04 | demo/api/specs/fixtures/expected-findings | tests/integration/test_demo.py + test_openapi static oracle | c5d3e0f/27ee0ba |
| E03-T05 | demo/api/specs/fixtures/expected-findings | tests/integration/test_demo.py + test_openapi static oracle | c5d3e0f/27ee0ba |
| E04-T01 | api/auth/routes, adapters/crypto/models/transport; UI | test_release auth/project/SSRF, test_cli expiry, browser negative | c5d3e0f/30605f0/27ee0ba |
| E04-T02 | api/auth/routes, adapters/crypto/models/transport; UI | test_release auth/project/SSRF, test_cli expiry, browser negative | c5d3e0f/30605f0/27ee0ba |
| E04-T03 | api/auth/routes, adapters/crypto/models/transport; UI | test_release auth/project/SSRF, test_cli expiry, browser negative | c5d3e0f/30605f0/27ee0ba |
| E04-T04 | api/auth/routes, adapters/crypto/models/transport; UI | test_release auth/project/SSRF, test_cli expiry, browser negative | c5d3e0f/30605f0/27ee0ba |
| E04-T05 | api/auth/routes, adapters/crypto/models/transport; UI | test_release auth/project/SSRF, test_cli expiry, browser negative | c5d3e0f/30605f0/27ee0ba |
| E04-T06 | api/auth/routes, adapters/crypto/models/transport; UI | test_release auth/project/SSRF, test_cli expiry, browser negative | c5d3e0f/30605f0/27ee0ba |
| E05-T01 | domain/openapi/diff, adapters/importer; Contracts UI | test_openapi/importer, test_release upload/export, E2E contract-only | c5d3e0f/30605f0/27ee0ba |
| E05-T02 | domain/openapi/diff, adapters/importer; Contracts UI | test_openapi/importer, test_release upload/export, E2E contract-only | c5d3e0f/30605f0/27ee0ba |
| E05-T03 | domain/openapi/diff, adapters/importer; Contracts UI | test_openapi/importer, test_release upload/export, E2E contract-only | c5d3e0f/30605f0/27ee0ba |
| E05-T04 | domain/openapi/diff, adapters/importer; Contracts UI | test_openapi/importer, test_release upload/export, E2E contract-only | c5d3e0f/30605f0/27ee0ba |
| E05-T05 | domain/openapi/diff, adapters/importer; Contracts UI | test_openapi/importer, test_release upload/export, E2E contract-only | c5d3e0f/30605f0/27ee0ba |
| E05-T06 | domain/openapi/diff, adapters/importer; Contracts UI | test_openapi/importer, test_release upload/export, E2E contract-only | c5d3e0f/30605f0/27ee0ba |
| E06-T01 | domain/configuration, generation, application/configuration; Scenarios UI | test_configuration/generation, release/preflight/manifest/replay | c5d3e0f/30605f0/27ee0ba |
| E06-T02 | domain/configuration, generation, application/configuration; Scenarios UI | test_configuration/generation, release/preflight/manifest/replay | c5d3e0f/30605f0/27ee0ba |
| E06-T03 | domain/configuration, generation, application/configuration; Scenarios UI | test_configuration/generation, release/preflight/manifest/replay | c5d3e0f/30605f0/27ee0ba |
| E06-T04 | domain/configuration, generation, application/configuration; Scenarios UI | test_configuration/generation, release/preflight/manifest/replay | c5d3e0f/30605f0/27ee0ba |
| E06-T05 | domain/configuration, generation, application/configuration; Scenarios UI | test_configuration/generation, release/preflight/manifest/replay | c5d3e0f/30605f0/27ee0ba |
| E06-T06 | domain/configuration, generation, application/configuration; Scenarios UI | test_configuration/generation, release/preflight/manifest/replay | c5d3e0f/30605f0/27ee0ba |
| E07-T01 | models/migration/runs/worker/server; Runs UI | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | c5d3e0f/30605f0/27ee0ba |
| E07-T02 | models/migration/runs/worker/server; Runs UI | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | c5d3e0f/30605f0/27ee0ba |
| E07-T03 | models/migration/runs/worker/server; Runs UI | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | c5d3e0f/30605f0/27ee0ba |
| E07-T04 | models/migration/runs/worker/server; Runs UI | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | c5d3e0f/30605f0/27ee0ba |
| E07-T05 | models/migration/runs/worker/server; Runs UI | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | c5d3e0f/30605f0/27ee0ba |
| E07-T06 | models/migration/runs/worker/server; Runs UI | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | c5d3e0f/30605f0/27ee0ba |
| E07-T07 | models/migration/runs/worker/server; Runs UI | test_queue5, test_release/retention, transport faults, E2E cancel/unavailable | c5d3e0f/30605f0/27ee0ba |
| E08-T01 | domain/comparison/configuration; policy/filter UI | test_comparison: raw validation/normalization/exception/access + real broken/fixed | c5d3e0f/30605f0/27ee0ba |
| E08-T02 | domain/comparison/configuration; policy/filter UI | test_comparison: raw validation/normalization/exception/access + real broken/fixed | c5d3e0f/30605f0/27ee0ba |
| E08-T03 | domain/comparison/configuration; policy/filter UI | test_comparison: raw validation/normalization/exception/access + real broken/fixed | c5d3e0f/30605f0/27ee0ba |
| E08-T04 | domain/comparison/configuration; policy/filter UI | test_comparison: raw validation/normalization/exception/access + real broken/fixed | c5d3e0f/30605f0/27ee0ba |
| E08-T05 | domain/comparison/configuration; policy/filter UI | test_comparison: raw validation/normalization/exception/access + real broken/fixed | c5d3e0f/30605f0/27ee0ba |
| E08-T06 | domain/comparison/configuration; policy/filter UI | test_comparison: raw validation/normalization/exception/access + real broken/fixed | c5d3e0f/30605f0/27ee0ba |
| E09-T01 | reports/routes/runs/admin; RunDetail/Settings | test_release/report schema/exports/replay + test_retention3 + E2E | c5d3e0f/30605f0/27ee0ba |
| E09-T02 | reports/routes/runs/admin; RunDetail/Settings | test_release/report schema/exports/replay + test_retention3 + E2E | c5d3e0f/30605f0/27ee0ba |
| E09-T03 | reports/routes/runs/admin; RunDetail/Settings | test_release/report schema/exports/replay + test_retention3 + E2E | c5d3e0f/30605f0/27ee0ba |
| E09-T04 | reports/routes/runs/admin; RunDetail/Settings | test_release/report schema/exports/replay + test_retention3 + E2E | c5d3e0f/30605f0/27ee0ba |
| E09-T05 | reports/routes/runs/admin; RunDetail/Settings | test_release/report schema/exports/replay + test_retention3 + E2E | c5d3e0f/30605f0/27ee0ba |
| E09-T06 | reports/routes/runs/admin; RunDetail/Settings | test_release/report schema/exports/replay + test_retention3 + E2E | c5d3e0f/30605f0/27ee0ba |
| E10-T01 | cli, tools/pipeline/release, .github/workflows | test_cli + release CLI0/1, local14step pipeline; hosted not run | c5d3e0f/27ee0ba |
| E10-T02 | cli, tools/pipeline/release, .github/workflows | test_cli + release CLI0/1, local14step pipeline; hosted not run | c5d3e0f/27ee0ba |
| E10-T03 | cli, tools/pipeline/release, .github/workflows | test_cli + release CLI0/1, local14step pipeline; hosted not run | c5d3e0f/27ee0ba |
| E10-T04 | cli, tools/pipeline/release, .github/workflows | test_cli + release CLI0/1, local14step pipeline; hosted not run | c5d3e0f/27ee0ba |
| E11-T01 | frontend/src/tests/e2e | npm check/build,5Vitest,2real Playwright,3widths/axe | 30605f0/27ee0ba |
| E11-T02 | frontend/src/tests/e2e | npm check/build,5Vitest,2real Playwright,3widths/axe | 30605f0/27ee0ba |
| E11-T03 | frontend/src/tests/e2e | npm check/build,5Vitest,2real Playwright,3widths/axe | 30605f0/27ee0ba |
| E11-T04 | frontend/src/tests/e2e | npm check/build,5Vitest,2real Playwright,3widths/axe | 30605f0/27ee0ba |
| E11-T05 | frontend/src/tests/e2e | npm check/build,5Vitest,2real Playwright,3widths/axe | 30605f0/27ee0ba |
| E11-T06 | frontend/src/tests/e2e | npm check/build,5Vitest,2real Playwright,3widths/axe | 30605f0/27ee0ba |
| E12-T01 | SECURITY/TESTING/evidence, caps/logging/transport | pipeline/audits/secret scan/real fault tests; scope limits explicit | c5d3e0f/27ee0ba |
| E12-T03 | SECURITY/TESTING/evidence, caps/logging/transport | pipeline/audits/secret scan/real fault tests; scope limits explicit | c5d3e0f/27ee0ba |
| E12-T06 | SECURITY/TESTING/evidence, caps/logging/transport | pipeline/audits/secret scan/real fault tests; scope limits explicit | c5d3e0f/27ee0ba |
| E13-T06 | docs/operations, operations.py/rehearsal helpers | restore/update-rollback evidence, external deploy not performed | c5d3e0f/27ee0ba |
| E14-T01 | DEMO/CHANGELOG/README/RTM/PROGRESS/report | clean_start, browser rehearsal, structural docs check; final doc commit pending | 27ee0ba; doc commit pending |
| E14-T02 | DEMO/CHANGELOG/README/RTM/PROGRESS/report | clean_start, browser rehearsal, structural docs check; final doc commit pending | 27ee0ba; doc commit pending |
| E14-T03 | DEMO/CHANGELOG/README/RTM/PROGRESS/report | clean_start, browser rehearsal, structural docs check; final doc commit pending | 27ee0ba; doc commit pending |
| E14-T04 | DEMO/CHANGELOG/README/RTM/PROGRESS/report | clean_start, browser rehearsal, structural docs check; final doc commit pending | 27ee0ba; doc commit pending |

Открытые карточки с точной причиной находятся в PLAN checkpoint LOG-010. Полный pentest, Linux/runtime, A-06, native redistribution legal approval и production/external-backup не подменены успешными unit tests.

Расширение AC-01: configuration.spec.ts создаёт project/specs/environments/configuration через UI без seed, preflight/run/details/export passed. Полный набор3browser tests прошёл из clean archive, evidence browser-regression.json. Test revision b89eb43; содержимое source подтверждено f62aace, runtime trees совпадают с tested27ee0ba.
