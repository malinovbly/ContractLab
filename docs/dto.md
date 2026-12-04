# Контракты DTO v1

Фактическая OpenAPI reference: api.openapi.json; 29 generated component schemas и frontend/src/generated/api.ts. `POST runs/replay` возвращает 202, Location и Idempotency-Expires-At (UTC); срок ключа 24ч, deleted retained result в этом окне даёт410, конфликт payload409.

Все входные DTO: extra=forbid, bounded поля, UUID ссылки одного project. UTC ISO-8601. ConfigurationRevision содержит schema_version=1, две spec/environment revisions, selected GET operations, actor slots/credential refs отдельно по сторонам, fixture mapping, manual cases, normalization, exceptions, budgets. Immutable после создания.

Manifest v1: seed, engine versions, cases со stable_case_id, method=GET, path/query, mode positive/negative/manual, actor slot, точными assertions и per-side fixture mappings. Credential plaintext и revision IDs отсутствуют. Каноническая сериализация сортирует object keys, запрещает NaN; digest SHA-256; encrypted at rest. До исполнения сохраняется целиком. Replay копирует manifest; новые credential refs — только run snapshot.

Report v1: mode, lifecycle status, gate, coverage, findings, redacted observations, snapshot hashes/engine versions, parent lineage и разрешённые replay changes. Точная форма docs/report.schema.json. Gate: cancelled→3, incomplete→2, regression→1, pass→0. Coverage разделяет static и execution. Zero/skip/baseline defect никогда не release pass.

Problem errors: type,title,status,code,detail,instance,request_id,field_errors. Значения недоверенного ввода не повторяются в error. HTTP коды и endpoint index: ARCHITECTURE.md. TS API types генерируются из фактического FastAPI OpenAPI в E04/E10, drift check обязателен.
